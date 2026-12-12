import io
import unittest
from datetime import datetime
from pathlib import Path
from typing import Iterator
from uuid import UUID
from unittest.mock import patch

import pandas as pd
from docx import Document
from fastapi.testclient import TestClient
from google.genai import errors
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.database.connection import get_db
from app.config import settings
from app.main import app
from app.models import AnalysisHistory
from app.models.monitoring import AlertUser
from app.routes.hardware import (
    HARDWARE_ANALYSIS_CONTRACT_VERSION,
    HARDWARE_ANALYSIS_ORCHESTRATOR_VERSION,
)
from app.services.analysis_history_service import create_analysis_history
from app.services.multi_file_service import store_merged_hardware_dataset


class AnalysisHistoryModelTests(unittest.TestCase):
    def test_analysis_history_persists_analysis_payload(self):
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)

        with Session(engine) as session:
            history = AnalysisHistory(
                analysis_type="hardware",
                title="Hardware report",
                summary="Analysis completed.",
                source_filename="production.csv",
                dataset_id="dataset-123",
                result_data={
                    "kpis": [{"name": "Production", "value": 100}],
                    "ai_analysis": {"summary": "Stable."},
                },
            )
            session.add(history)
            session.commit()

            saved = session.scalar(
                select(AnalysisHistory).where(
                    AnalysisHistory.id == history.id
                )
            )

            self.assertIsNotNone(saved)
            assert saved is not None
            self.assertEqual(saved.analysis_type, "hardware")
            self.assertEqual(saved.source_filename, "production.csv")
            self.assertEqual(saved.dataset_id, "dataset-123")
            self.assertEqual(
                saved.result_data["kpis"][0]["value"],
                100,
            )
            self.assertIsInstance(saved.created_at, datetime)

        engine.dispose()


class AnalysisHistoryAPITests(unittest.TestCase):
    def setUp(self):
        self.auth_secret = settings.ALERT_AUTH_SECRET
        self.bootstrap_token = settings.ALERT_BOOTSTRAP_TOKEN
        settings.ALERT_AUTH_SECRET = "test-analysis-history-auth-secret-32"
        settings.ALERT_BOOTSTRAP_TOKEN = "test-analysis-history-bootstrap"
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)

        def override_get_db() -> Iterator[Session]:
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)
        bootstrap = self.client.post(
            "/api/monitoring/auth/bootstrap-admin",
            json={
                "email": "history-admin@example.test",
                "password": "secure-test-password",
                "display_name": "History Admin",
                "bootstrap_token": "test-analysis-history-bootstrap",
            },
        )
        self.assertEqual(bootstrap.status_code, 201, bootstrap.text)
        self.client.headers.update(
            {"Authorization": f"Bearer {bootstrap.json()['access_token']}"}
        )

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        settings.ALERT_AUTH_SECRET = self.auth_secret
        settings.ALERT_BOOTSTRAP_TOKEN = self.bootstrap_token
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _store_dataset(self, dataframe: pd.DataFrame) -> str:
        with Session(self.engine) as session:
            owner_user_id = session.scalar(select(AlertUser.id))
            assert owner_user_id is not None
            return store_merged_hardware_dataset(
                dataframe,
                owner_user_id=owner_user_id,
                db=session,
            )

    def _create_history(
        self,
        *,
        analysis_type: str = "hardware",
        title: str = "Hardware report",
        result_data: dict | None = None,
    ) -> AnalysisHistory:
        with Session(self.engine) as session:
            return create_analysis_history(
                session,
                analysis_type=analysis_type,
                title=title,
                summary="Analysis completed.",
                source_filename="production.csv",
                dataset_id="dataset-123",
                result_data=result_data or {"kpis": [{"value": 100}]},
            )

    def test_history_list_is_paginated_filtered_and_excludes_result(self):
        first = self._create_history(title="First")
        self._create_history(analysis_type="production", title="Other type")
        latest = self._create_history(title="Latest")

        statements = []

        def capture_statement(
            _connection,
            _cursor,
            statement,
            _parameters,
            _context,
            _executemany,
        ):
            if "FROM analysis_history" in statement:
                statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", capture_statement)
        try:
            response = self.client.get(
                "/api/history",
                params={
                    "page": 1,
                    "page_size": 1,
                    "analysis_type": "hardware",
                },
            )
        finally:
            event.remove(
                self.engine,
                "before_cursor_execute",
                capture_statement,
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["pagination"], {
            "page": 1,
            "page_size": 1,
            "total": 2,
            "total_pages": 2,
        })
        self.assertEqual(data["items"][0]["id"], latest.id)
        self.assertNotIn("result_data", data["items"][0])
        self.assertNotEqual(first.id, latest.id)
        list_query = statements[-1].casefold()
        self.assertNotIn("result_data", list_query)
        self.assertNotIn("evidence", list_query)

    def test_history_detail_includes_result_and_missing_id_is_404(self):
        history = self._create_history(
            result_data={"kpis": [{"name": "Production", "value": 100}]}
        )

        response = self.client.get(f"/api/history/{history.id}")
        missing_response = self.client.get("/api/history/999")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["result_data"]["kpis"][0]["value"],
            100,
        )
        self.assertIn("created_at", response.json())
        self.assertEqual(missing_response.status_code, 404)

    def test_delete_removes_only_requested_record(self):
        deleted_history = self._create_history(title="Delete me")
        retained_history = self._create_history(title="Keep me")

        response = self.client.delete(
            f"/api/history/{deleted_history.id}"
        )
        retained_response = self.client.get(
            f"/api/history/{retained_history.id}"
        )
        missing_response = self.client.delete(
            f"/api/history/{deleted_history.id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], deleted_history.id)
        self.assertEqual(retained_response.status_code, 200)
        self.assertEqual(missing_response.status_code, 404)

    def test_history_list_validates_pagination_parameters(self):
        for params in (
            {"page": 0},
            {"page_size": 101},
            {"analysis_type": ""},
        ):
            with self.subTest(params=params):
                response = self.client.get("/api/history", params=params)
                self.assertEqual(response.status_code, 422)

    def test_hardware_analyze_returns_versioned_trace_and_links_history(self):
        analysis_result = {
            "title": "Hardware analysis",
            "summary": "Analysis summary.",
            "data_quality": {"quality_score": 95},
            "daily_production": [{"date": "2026-10-01", "production": 100}],
            "evidence": [
                {"evidence_id": "EV-1"},
                {"evidence_id": "EV-2"},
            ],
            "specialized_hardware_analysis": {
                "analyzer_versions": {},
                "analyzer_rule_versions": {},
                "analyzers": [{
                    "evidence": [
                        {"evidence_id": "EV-1"},
                        {"evidence_id": "EV-2"},
                    ],
                }],
            },
        }

        with patch(
            "app.routes.hardware.analyze_hardware_dataframe",
            return_value=analysis_result,
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                files={
                    "file": (
                        "production.csv",
                        b"Model,Production\nA,100\n",
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["title"], analysis_result["title"])
        self.assertEqual(payload["summary"], analysis_result["summary"])
        context = payload["analysis_context"]
        self.assertEqual(
            context["contract_version"],
            HARDWARE_ANALYSIS_CONTRACT_VERSION,
        )
        self.assertEqual(context["orchestrator"]["id"], "hardware_upload_analysis")
        self.assertEqual(context["source"]["filename"], "production.csv")
        self.assertEqual(len(context["source"]["sha256"]), 64)
        self.assertEqual(
            context["source"]["file_size_bytes"],
            len(b"Model,Production\nA,100\n"),
        )
        self.assertEqual(context["pipeline"]["ai_status"], "not_reported")
        self.assertIn("rule_versions", context["pipeline"])
        self.assertEqual(context["pipeline"]["evidence_reference_count"], 2)
        UUID(context["run_id"])
        self.assertTrue(response.headers.get("X-Request-ID"))
        self.assertIsNotNone(payload["analysis_history_id"])
        with Session(self.engine) as session:
            history = session.get(AnalysisHistory, payload["analysis_history_id"])
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(history.analysis_type, "hardware_analysis")
            self.assertEqual(
                history.result_data["analysis_type"],
                history.analysis_type,
            )
            self.assertEqual(
                history.result_data["analysis_contract"]["contract_version"],
                "1.0.0",
            )
            self.assertEqual(history.source_filename, "production.csv")
            self.assertEqual(history.summary, "Analysis summary.")
            self.assertEqual(
                history.result_data["analysis_context"]["run_id"],
                context["run_id"],
            )
            self.assertEqual(
                history.source_file_sha256,
                context["source"]["sha256"],
            )
            self.assertEqual(
                history.algorithm_version,
                "hardware-upload-orchestrator-"
                f"{HARDWARE_ANALYSIS_ORCHESTRATOR_VERSION}",
            )
        history_response = self.client.get(
            f"/api/history/{payload['analysis_history_id']}"
        )
        self.assertEqual(history_response.status_code, 200)
        self.assertEqual(
            history_response.json()["result_data"]["analysis_context"]["run_id"],
            context["run_id"],
        )
        self.assertEqual(
            history_response.json()["algorithm_version"],
            "hardware-upload-orchestrator-"
            f"{HARDWARE_ANALYSIS_ORCHESTRATOR_VERSION}",
        )

    def test_hardware_analyze_does_not_expose_internal_errors(self):
        with patch(
            "app.routes.hardware.analyze_hardware_dataframe",
            side_effect=RuntimeError("postgres-secret-connection-detail"),
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                files={
                    "file": (
                        "sensor.csv",
                        b"Sensor,Value,Unit,Device\nCPU Temperature,80,C,CPU\n",
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("postgres-secret-connection-detail", response.text)
        self.assertIn("X-Request-ID", response.headers)
        self.assertIn("X-Request-ID", response.json()["detail"])

    def test_hardware_analysis_uses_the_shared_authenticated_api(self):
        self.client.headers.pop("Authorization", None)

        response = self.client.post(
            "/api/hardware/analyze",
            files={
                "file": (
                    "sensor.csv",
                    b"Sensor,Value,Unit,Device\nCPU Temperature,80,C,CPU\n",
                    "text/csv",
                )
            },
        )

        self.assertEqual(response.status_code, 401)

    def test_hardware_fixture_flows_through_orchestrator_to_history(self):
        fixture_path = (
            Path(__file__).resolve().parents[1]
            / "test_data"
            / "phase2_universal_csv_test.csv"
        )
        content = fixture_path.read_bytes()
        with patch(
            "app.routes.hardware.generate_hardware_ai_response",
            return_value={"ai_status": "available"},
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                files={
                    "file": (
                        fixture_path.name,
                        content,
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        context = payload["analysis_context"]
        self.assertEqual(context["source"]["row_count"], 6)
        self.assertEqual(context["source"]["column_count"], 4)
        self.assertEqual(context["pipeline"]["ai_status"], "available")
        self.assertGreater(context["pipeline"]["evidence_reference_count"], 0)
        self.assertEqual(
            set(context["pipeline"]["analyzer_versions"]),
            set(payload["analysis_routing"]["selected_analyzer_ids"]),
        )
        stages = {
            stage["id"]: stage["status"]
            for stage in context["pipeline"]["stages"]
        }
        for stage in (
            "dataset_classification",
            "hardware_profile",
            "telemetry",
            "specialized_hardware_analysis",
            "cross_domain_hardware_intelligence",
            "hardware_reasoning",
            "advanced_hardware_intelligence",
        ):
            self.assertEqual(stages[stage], "completed")
        self.assertEqual(len(payload["telemetry"]["records"]), 6)

        history_response = self.client.get(
            f"/api/history/{payload['analysis_history_id']}"
        )
        self.assertEqual(history_response.status_code, 200)
        saved = history_response.json()["result_data"]
        self.assertEqual(saved["analysis_context"]["run_id"], context["run_id"])
        self.assertEqual(saved["telemetry"]["records"], payload["telemetry"]["records"])

    def test_hardware_api_returns_and_saves_python_fallback_on_gemini_503(self):
        gemini_error = errors.APIError(
            503,
            {
                "error": {
                    "message": "model is temporarily unavailable",
                }
            },
        )

        with (
            patch(
                "app.services.hardware_service.generate_ai_insights",
                side_effect=gemini_error,
            ),
            patch(
                "app.services.hardware_service.analyze_hardware_deep",
                side_effect=TimeoutError("Gemini request timed out"),
            ),
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                files={
                    "file": (
                        "production.csv",
                        (
                            "Date,Product,Model,Production,Defects,Downtime\n"
                            "2026-10-01,Product A,Model A,100,2,5\n"
                        ).encode(),
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["ai_status"], "temporarily_unavailable")
        self.assertEqual(
            payload["ai_analysis"]["ai_status"],
            "temporarily_unavailable",
        )
        self.assertEqual(payload["kpis"][0]["value"], 100)
        self.assertEqual(
            payload["ai_error"],
            "Dịch vụ AI hiện tạm thời không khả dụng. "
            "Các chỉ số được tính bằng Python vẫn có thể sử dụng.",
        )
        self.assertNotEqual(payload["ai_status"], "available")

        with Session(self.engine) as session:
            history = session.scalar(select(AnalysisHistory))
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(history.analysis_type, "hardware_analysis")
            self.assertEqual(history.result_data["ai_status"], "temporarily_unavailable")
            self.assertEqual(history.result_data["kpis"][0]["value"], 100)

    def test_hardware_analyze_adds_custom_prompt_response_after_analysis(self):
        analysis_result = {
            "title": "Hardware analysis",
            "summary": "Analysis summary.",
            "data_quality": {"quality_score": 95},
        }
        custom_response = "Ưu tiên theo dõi sản lượng trong các kỳ tiếp theo."

        with (
            patch(
                "app.routes.hardware.analyze_hardware_dataframe",
                return_value=analysis_result.copy(),
            ),
            patch(
                "app.routes.hardware.generate_hardware_ai_response",
                return_value={
                    "ai_status": "available",
                    "custom_prompt_response": custom_response,
                },
            ) as custom_prompt,
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                data={"custom_prompt": "Nên ưu tiên theo dõi điều gì?"},
                files={
                    "file": (
                        "production.csv",
                        b"Model,Production\nA,100\n",
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["custom_prompt_response"],
            custom_response,
        )
        prompt_input, submitted_prompt = custom_prompt.call_args.args
        self.assertEqual(submitted_prompt, "Nên ưu tiên theo dõi điều gì?")
        self.assertEqual(prompt_input["title"], analysis_result["title"])
        self.assertIn("hardware_reasoning", prompt_input)
        with Session(self.engine) as session:
            history = session.scalar(select(AnalysisHistory))
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(
                history.result_data["custom_prompt_response"],
                custom_response,
            )

    def test_hardware_analyze_accepts_docx_table(self):
        document = Document()
        table = document.add_table(rows=2, cols=2)
        for cell, value in zip(
            table.rows[0].cells,
            ("Product", "Production"),
        ):
            cell.text = value
        for cell, value in zip(
            table.rows[1].cells,
            ("Laptop", "100"),
        ):
            cell.text = value
        buffer = io.BytesIO()
        document.save(buffer)
        analysis_result = {
            "title": "Hardware analysis",
            "summary": "Analysis summary.",
            "data_quality": {"quality_score": 95},
        }

        with patch(
            "app.routes.hardware.analyze_hardware_dataframe",
            return_value=analysis_result,
        ) as analyze:
            response = self.client.post(
                "/api/hardware/analyze",
                files={
                    "file": (
                        "production.docx",
                        buffer.getvalue(),
                        "application/vnd.openxmlformats-officedocument."
                        "wordprocessingml.document",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), analysis_result)
        dataframe = analyze.call_args.args[0]
        self.assertEqual(dataframe.columns.tolist(), ["Product", "Production"])
        self.assertEqual(dataframe.iloc[0]["Production"], "100")

    def test_custom_prompt_failure_does_not_replace_main_analysis(self):
        analysis_result = {
            "title": "Hardware analysis",
            "summary": "Analysis summary.",
            "data_quality": {"quality_score": 95},
        }

        with (
            patch(
                "app.routes.hardware.analyze_hardware_dataframe",
                return_value=analysis_result.copy(),
            ),
            patch(
                "app.services.hardware_service.generate_custom_hardware_response",
                side_effect=RuntimeError("Gemini unavailable"),
            ),
            patch(
                "app.services.hardware_service.settings.GEMINI_API_KEY",
                "test-api-key",
            ),
            self.assertLogs("app.services.hardware_service", level="WARNING"),
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                data={"custom_prompt": "Tóm tắt."},
                files={
                    "file": (
                        "production.csv",
                        b"Model,Production\nA,100\n",
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["summary"], "Analysis summary.")
        self.assertEqual(
            payload["custom_prompt_error"],
            "Không thể hoàn tất phần diễn giải AI; kết quả phân tích "
            "xác định vẫn được giữ nguyên.",
        )

    def test_hardware_compare_saves_result_with_ai_status(self):
        comparison_result = {
            "summary": "Comparison summary.",
            "models": {"model_a": "A", "model_b": "B"},
        }
        ai_result = {"summary": "AI comparison."}

        with (
            patch(
                "app.routes.hardware.compare_hardware_models",
                return_value=comparison_result.copy(),
            ),
            patch(
                "app.routes.hardware.analyze_hardware_comparison",
                return_value=ai_result,
            ),
        ):
            response = self.client.post(
                "/api/hardware/compare",
                data={"model_a": "A", "model_b": "B"},
                files={
                    "file": (
                        "models.csv",
                        b"Model,Production\nA,100\nB,90\n",
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ai_analysis"], ai_result)
        self.assertEqual(response.json()["ai_status"], "available")
        with Session(self.engine) as session:
            history = session.scalar(select(AnalysisHistory))
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(history.analysis_type, "hardware_comparison")
            self.assertEqual(history.title, "So sánh 2 model phần cứng")
            self.assertEqual(history.result_data["ai_status"], "available")

    def test_hardware_trend_saves_history_and_dataset_id(self):
        dataset_id = self._store_dataset(
            pd.DataFrame(
                {
                    "Date": ["2026-10-01"],
                    "Production": [100],
                    "Defects": [2],
                }
            )
        )
        trend_result = {
            "summary": {"totals": {"production": 100}},
            "time_series": [{"period_start": "2026-10-01"}],
        }
        ai_result = {"summary": "Trend analysis."}

        with (
            patch(
                "app.routes.hardware.analyze_hardware_trends",
                return_value=trend_result.copy(),
            ),
            patch(
                "app.routes.hardware.analyze_hardware_trends_with_ai",
                return_value=ai_result,
            ),
        ):
            response = self.client.post(
                "/api/hardware/trends",
                json={"dataset_id": dataset_id, "granularity": "day"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ai_status"], "available")
        with Session(self.engine) as session:
            history = session.scalar(select(AnalysisHistory))
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(history.analysis_type, "hardware_trends")
            self.assertEqual(history.dataset_id, dataset_id)
            self.assertEqual(history.result_data["ai_analysis"], ai_result)

    def test_failed_history_save_does_not_fail_successful_analysis(self):
        analysis_result = {
            "title": "Hardware analysis",
            "summary": "Analysis summary.",
            "data_quality": {"quality_score": 95},
        }

        with (
            patch(
                "app.routes.hardware.analyze_hardware_dataframe",
                return_value=analysis_result,
            ),
            patch(
                "app.routes.hardware.create_analysis_history",
                side_effect=RuntimeError("database unavailable"),
            ),
            self.assertLogs(
                "app.routes.hardware",
                level="ERROR",
            ) as captured_logs,
        ):
            response = self.client.post(
                "/api/hardware/analyze",
                files={
                    "file": (
                        "production.csv",
                        b"Model,Production\nA,100\n",
                        "text/csv",
                    )
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), analysis_result)
        self.assertTrue(
            any(
                "Could not save hardware analysis history" in message
                for message in captured_logs.output
            )
        )

    def test_manufacturing_intelligence_api_returns_and_saves_unified_result(self):
        response = self.client.post(
            "/api/intelligence/analyze",
            data={
                "analysis_question": "Phân tích KPI",
                "include_ai": "false",
                "source_timezone": "UTC",
            },
            files={
                "file": (
                    "production.csv",
                    (
                        "Date,Production,Defects,Downtime\n"
                        "2026-10-01,100,2,5\n"
                        "2026-10-02,120,3,7\n"
                    ).encode(),
                    "text/csv",
                )
            },
        )

        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["ai_status"], "not_requested")
        self.assertEqual(payload["kpi_results"]["production"]["value"], 220)
        self.assertTrue(payload["evidence_references"])
        self.assertIn("analysis_history_id", payload)
        with Session(self.engine) as session:
            history = session.get(AnalysisHistory, payload["analysis_history_id"])
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(
                history.analysis_type,
                "manufacturing_intelligence",
            )
            self.assertEqual(history.result_data["schema_version"], "2.0")
            self.assertEqual(
                history.source_filename,
                "production.csv",
            )

    def test_production_intelligence_api_returns_plan_actual_and_evidence(self):
        response = self.client.post(
            "/api/production/analyze",
            data={
                "include_ai": "false",
                "source_timezone": "UTC",
            },
            files={
                "file": (
                    "production.csv",
                    (
                        "Date,Line,Shift,Process,Production,Planned Production,"
                        "Available Time,Operating Time\n"
                        "2026-10-01,Line A,Day,Cut,90,100,480,450\n"
                        "2026-10-01,Line B,Night,Pack,100,100,480,400\n"
                    ).encode(),
                    "text/csv",
                )
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        intelligence = payload["production_intelligence"]
        self.assertEqual(intelligence["schema_version"], "2.1")
        self.assertEqual(
            intelligence["kpi_results"]["production_achievement_rate"]["value"],
            95,
        )
        self.assertEqual(intelligence["plan_vs_actual"]["variance"]["value"], -10)
        self.assertTrue(payload["evidence"])
        self.assertEqual(payload["ai_status"], "not_requested")
        with Session(self.engine) as session:
            history = session.scalar(select(AnalysisHistory))
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(
                history.analysis_type,
                "production_analysis",
            )
            self.assertEqual(
                history.algorithm_version,
                "production-intelligence-v2.1",
            )

    def test_quality_intelligence_api_saves_quality_only_file_to_history(self):
        response = self.client.post(
            "/api/quality/analyze",
            data={
                "include_ai": "false",
                "source_timezone": "UTC",
            },
            files={
                "file": (
                    "quality.csv",
                    (
                        "Date,Product,Line,Shift,Process,Process Sequence,Batch,"
                        "Inspected,Defective Units,Defects,First Pass Inspected,"
                        "First Pass Passed,Reworked Units,Scrapped Units,Defect Type\n"
                        "2026-11-01,Widget,Line A,Day,Cut,1,B-1,100,8,10,100,90,5,3,Scratch\n"
                        "2026-11-01,Widget,Line A,Day,Pack,2,B-1,90,4,5,90,81,2,1,Crack\n"
                    ).encode(),
                    "text/csv",
                )
            },
        )

        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        self.assertEqual(payload["schema_version"], "2.2")
        self.assertEqual(payload["ai_status"], "not_requested")
        self.assertEqual(
            payload["kpi_results"]["total_inspected"]["value"],
            190,
        )
        self.assertEqual(payload["kpi_results"]["rty"]["value"], 81)
        self.assertTrue(payload["evidence_references"])
        with Session(self.engine) as session:
            history = session.get(
                AnalysisHistory,
                payload["analysis_history_id"],
            )
            self.assertIsNotNone(history)
            assert history is not None
            self.assertEqual(history.analysis_type, "quality_analysis")
            self.assertEqual(
                history.algorithm_version,
                "quality-intelligence-v2.2",
            )
            self.assertEqual(history.source_filename, "quality.csv")


if __name__ == "__main__":
    unittest.main()
