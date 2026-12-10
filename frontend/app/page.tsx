
"use client";

import {
  FormEvent,
  MouseEvent,
  useEffect,
  useMemo,
  useState,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import FileDropzone from "../components/file-dropzone";
import HomeFeatureIllustration from "../components/home-feature-illustration";
import { apiFetch } from "../lib/api";
import {
  AUTH_CHANGED_EVENT,
  hasAuthToken,
  redirectToLogin,
} from "../lib/auth";

const SUPPORTED_HARDWARE_FILE_EXTENSIONS = [
  ".csv",
  ".xlsx",
  ".pdf",
  ".docx",
  ".json",
  ".xml",
  ".txt",
  ".log",
  ".html",
  ".htm",
  ".png",
  ".jpg",
  ".jpeg",
  ".parquet",
  ".prom",
  ".metrics",
  ".openmetrics",
];

type KPI = {
  name: string;
  value: number | string | null;
  unit: string;
  description: string;
};

type AccessiblePlant = {
  id: number;
  name: string;
  factory_id: number | null;
  factory_name: string | null;
};

type ExportOrganization = {
  id: number;
  name: string;
};

type ExportFactory = {
  id: number;
  organization_id: number;
  name: string;
};

type PerformanceItem = {
  product?: string;
  model?: string;
  component?: string;
  supplier?: string;
  batch?: string;
  production: number;
  defects: number;
  defect_rate: number;
  downtime: number;
};

type DefectTypeAnalysis = {
  defect_type: string;
  defects: number;
};

type DailyProduction = {
  date: string;
  production: number;
  defects: number;
  defect_rate: number;
  downtime: number;
};

type DataScope = {
  has_product_data: boolean;
  has_model_data: boolean;
  has_component_data: boolean;
  has_supplier_data: boolean;
  has_batch_data: boolean;
  has_defect_type_data: boolean;
  has_quality_status_data: boolean;
  has_defect_data: boolean;
  has_downtime_data: boolean;
  has_date_data: boolean;
};

type DataQuality = {
  quality_score: number | null;
  quality_status: "good" | "warning" | "poor" | "not_assessed";
  scoring_basis: string;
  total_rows: number;
  data_rows: number;
  valid_rows: number | null;
  invalid_rows: number | null;
  empty_rows: number | null;
  duplicate_rows: number | null;
  missing_values: Record<string, number>;
  invalid_values: Record<string, number>;
  negative_values: Record<string, number>;
  missing_columns: string[];
  warnings: string[];
};

type DataProcessing = {
  rows_after_deduplication: number;
  rows_used_for_kpi: number;
  invalid_metric_rows_excluded: number;
  invalid_metric_rows_excluded_by_metric: Record<string, number>;
};

type GroupExtreme = {
  entity: string;
  value: number;
  unit: "percent" | "minutes" | "units";
  comparison_count: number;
};

type DailyChangeFinding = {
  detected: boolean;
  from_date?: string;
  to_date?: string;
  previous_production?: number;
  current_production?: number;
  change?: number;
  direction?: "increase" | "decrease" | "unchanged";
  reason?: string;
};

type BatchOutlierFinding = {
  entity: string;
  defect_rate: number;
};

type BatchAnomalyFinding = {
  detected: boolean;
  outliers: BatchOutlierFinding[];
  reason?: string;
};

type ModelDifferenceFinding = {
  detected: boolean;
  lowest_model?: string;
  lowest_defect_rate?: number;
  highest_model?: string;
  highest_defect_rate?: number;
  spread_percentage_points?: number;
  reason?: string;
};

type AnomalyAnalysis = {
  status: "completed" | "insufficient_data";
  findings: {
    highest_defect_rate?: Record<string, GroupExtreme>;
    highest_downtime?: Record<string, GroupExtreme>;
    lowest_production?: Record<string, GroupExtreme>;
    largest_daily_change?: DailyChangeFinding;
    unusual_batch_defect_rate?: BatchAnomalyFinding;
    model_quality_difference?: ModelDifferenceFinding;
  };
};

type AnalysisSection = {
  summary: string;
  key_observations: string[];
};

type EvidenceKey =
  | "production"
  | "defects"
  | "defect_rate"
  | "downtime"
  | "quality_score";

type RiskArea = {
  entity_type:
    | "product"
    | "model"
    | "component"
    | "supplier"
    | "batch"
    | "defect_type"
    | "date"
    | "data_quality";
  entity_name: string;
  risk_level: "low" | "medium" | "high" | "critical";
  evidence_keys: EvidenceKey[];
  observation: string;
  investigation_points: string[];
  evidence: {
    production?: number;
    defects?: number;
    defect_rate?: number;
    downtime?: number;
    quality_score?: number;
  };
};

type RecommendedAction = {
  priority: "low" | "medium" | "high" | "critical";
  action: string;
  target_type: string;
  target_name: string;
  reason: string;
};

type AIAnalysis = {
  executive_summary: AnalysisSection;
  production_analysis: AnalysisSection;
  quality_analysis: AnalysisSection;
  component_analysis: AnalysisSection;
  supplier_analysis: AnalysisSection;
  batch_analysis: AnalysisSection;
  downtime_analysis: AnalysisSection;
  risk_areas: RiskArea[];
  recommended_actions: RecommendedAction[];
};

type UnifiedAnalysisResult = {
  schema_version: "2.0";
  ai_status:
    | "not_requested"
    | "not_configured"
    | "available"
    | "error"
    | "validation_failed"
    | "insufficient_evidence";
  executive_summary: string;
  data_quality: {
    quality_score: number;
    quality_status: string;
    rows_used_for_analysis: number;
  };
  analysis_scope?: {
    input_records: number;
    valid_records: number;
    duplicate_records: number;
    invalid_records: number;
    empty_records: number;
    eligible_records: number;
    excluded_records: number;
    eligibility_basis: string;
  };
  metric_scope?: Record<
    string,
    {
      value: number | null;
      unit: string;
      record_count: number;
      excluded_records: number;
      source_available: boolean;
      exclusion_basis: string | null;
      basis: string;
      evidence_id: string | null;
    }
  >;
  kpi_results: Record<
    string,
    {
      value: number | null;
      unit: string;
      record_count: number;
      evidence_id: string | null;
      basis?: string;
    }
  >;
  detected_anomalies: Array<{
    metric: string;
    period: string;
    observed: number;
    unit: string;
    evidence_ids: string[];
  }>;
  evidence_references: Array<{ id: string; metric: string }>;
  analysis_limitations: string[];
  confidence_assessment?: {
    score: number;
    level: "high" | "medium" | "low";
    is_probability: false;
    method: string;
    rationale: string;
  };
};

type DatasetClassification = {
  domain: string;
  domains: string[];
  recognized_fields: string[];
  analyses: Record<
    string,
    {
      label: string;
      ready: boolean;
      matched_fields: string[];
    }
  >;
};

type AvailableDomainAnalysis = {
  title: string;
  summary: string;
  metrics: Record<string, { value: number | string | null; unit: string }>;
  limitations: string[];
};

type AnalyzerRoutingDecision = {
  analyzer_id: string;
  status: string;
  reason: string;
  explanation: string;
  matched_fields: string[];
  missing_fields: string[];
};

type SpecializedHardwareAnalysis = {
  executed_analyzer_ids?: string[];
  analysis_routing?: {
    status: string;
    selected_analyzer_ids: string[];
    decisions: AnalyzerRoutingDecision[];
  };
};

type DetectedHardwareStandard = {
  id: string;
  name: string;
  full_name: string;
  matched_aliases: string[];
  source_sheets?: string[];
  evidence?: Array<{
    basis: string;
    matched_fields: string[];
    matched_values: string[];
  }>;
  priority: "P0";
  domains: string[];
  attributes: string[];
  source: {
    name: string;
    url: string;
  };
};

type HardwareStandardsResult = {
  pack_id: string;
  priority: "P0";
  detected_standards: DetectedHardwareStandard[];
  detected_ids: string[];
  physical_hardware_focus: string[];
  firmware_focus: string[];
};

type StandardsDetectionReport = Record<
  string,
  {
    detected: boolean;
    structures?: number[];
    phases?: string[];
  }
>;

type HardwareProfile = {
  schema_version: string;
  raw_columns: string[];
  column_mapping: Record<string, string>;
  unknown_fields: Array<{
    source_column: string;
    inferred_category: string | null;
    inferred_type?: string;
    inferred_meaning?: string;
    source_sheet?: string;
  }>;
  hardware_categories: string[];
  recognized_sensors: Array<{
    source_column: string;
    sensor_id: string;
    unit: string;
    sensor_raw?: string;
    category?: string;
    domains?: string[];
    source_sheet?: string;
    sensor_name?: string | null;
  }>;
  measurement_normalizations?: Array<{
    raw_value: string | number | null;
    raw_unit: string | null;
    normalized_value: number | null;
    normalized_unit: string | null;
    unit_dimension: string | null;
    source_column: string;
    source_row: number;
    device_id?: string | null;
    source_record_id?: string | null;
    sensor_raw?: string | null;
    device_label?: string | null;
  }>;
  unit_mappings: Array<{
    source_column: string;
    source_unit: string;
    normalized_unit: string;
  }>;
  data_quality?: {
    status: string;
    completeness?: {
      status: string;
      finding_count: number;
      findings: Array<{
        type: string;
        source_column?: string;
        count?: number;
        source_rows?: number[];
      }>;
    };
    validity?: {
      status: string;
      finding_count: number;
      findings: Array<{
        type: string;
        severity?: string;
        source_column?: string;
        source_row?: number;
        raw_value?: string | number | null;
      }>;
    };
    temporal_integrity?: {
      status: string;
      invalid_timestamp_count: number;
      findings: Array<{
        type: string;
        severity?: string;
        source_column?: string;
        source_row?: number;
        raw_value?: string | number | null;
      }>;
    };
  };
  row_count: number;
  raw_values_preserved: boolean;
};

type HardwareWorkbookIngestion = {
  workbook_read: boolean;
  total_sheets: number;
  sheets_with_data: number;
  total_data_rows: number;
  hardware_data_rows: number;
  source_preserved: boolean;
  sheets: Array<{
    name: string;
    role: string;
    schema_key: string | null;
    detected_standards: string[];
    header_row: number | null;
    record_count: number;
    column_count: number;
    source_columns: Array<string | null>;
    empty_row_count: number;
    unknown_fields: Array<{
      source_column: string;
      inferred_category: string | null;
      inferred_type?: string;
      inferred_meaning?: string;
    }>;
  }>;
};

type HardwareWorkbookAnalysis = {
  analysis_type: string;
  raw_values_preserved: boolean;
  test_suite?: {
    status: string;
    execution_status: string;
    test_case_count: number;
    executed_count: number;
    test_area_counts: Record<string, number>;
    input_format_counts: Record<string, number>;
    expected_result_counts: Record<string, number>;
    expected_detection_criteria_rows: number;
    score: {
      earned_points: number;
      max_points: number;
      percentage: number | null;
    };
    accuracy: {
      correct_cases: number;
      evaluated_cases: number;
      percentage: number | null;
    };
    status_counts: Record<string, number>;
    group_results: Record<
      string,
      {
        test_case_count: number;
        score: number;
        max_score: number;
        accuracy: number | null;
        status_counts: Record<string, number>;
      }
    >;
    recognized_fields: string[];
    detected_standards: string[];
    relationships: Array<{
      test_id: string;
      relationship_type: string;
      identifier: string;
      source_paths: string[];
      evidence: string;
    }>;
    conflicts: Array<{
      test_id: string;
      field: string;
      values: string[];
      source_paths: string[];
      evidence: string;
    }>;
    error_counts: Record<string, number>;
    note: string;
    cases: Array<{
      test_id: string;
      test_area: string;
      standard_or_source: string;
      input_format: string;
      raw_input: string;
      expected_detection: string;
      expected_result: string;
      validation_focus: string;
      difficulty: string;
      notes: string;
      source_sheet: string;
      source_row: number;
      execution_status: string;
      actual?: {
        assessment: string;
        detected_domains: string[];
        detected_standards: Array<{ id: string; name: string }>;
        recognized_fields: string[];
        normalized_values: Array<{
          field: string;
          raw_value: string;
          raw_unit: string | null;
          normalized_value: number;
          normalized_unit: string;
          normalization_basis: string;
        }>;
        warnings: string[];
        unknowns: string[];
        relationships: Array<{
          relationship_type: string;
          identifier: string;
          source_paths: string[];
          evidence: string;
        }>;
        conflicts: Array<{
          field: string;
          values: string[];
          source_paths: string[];
          evidence: string;
        }>;
        error?: { type: string; message: string };
      };
      evaluation?: {
        status: string;
        score: number;
        max_score: number;
        checks: Array<{ id: string; status: string; points: number }>;
      };
    }>;
  };
  categories: Record<
    string,
    Array<{ source_sheet: string; matched_fields: string[] }>
  >;
  smbios_structures: Array<{
    source_sheet: string;
    structure_type: string;
    structure_names: string[];
    record_count: number;
    classification: string[];
  }>;
  sensor_readings: Array<{
    source_sheet: string;
    source_standard: string;
    source_row: number;
    sensor_name: string | null;
    sensor_type: string | null;
    reading: number | string;
    raw_value: number | string;
    source_column: string;
    raw_unit: string | null;
    unit: string | null;
    device: string | null;
    owner: string | null;
    health: string | null;
    status: string | null;
    timestamp: string | null;
    sensor_id?: string;
    lower_critical?: number | string;
    upper_critical?: number | string;
  }>;
  sheet_profiles: Array<{
    source_sheet: string;
    raw_columns: string[];
    column_mapping: Record<string, string>;
    unknown_fields: Array<{
      source_column: string;
      inferred_category: string | null;
      inferred_type: string;
      inferred_meaning: string;
    }>;
  }>;
  phase1_test_report?: {
    status: "PASS" | "FAIL";
    passed_count: number;
    failed_count: number;
    total_count: number;
    results: Array<{
      test_id: string;
      objective: string;
      expected_result: string;
      severity: string | null;
      status: "PASS" | "FAIL";
      evidence: string;
    }>;
  };
};

type HardwareResult = {
  analysis_type?: string;
  standards_detection?: StandardsDetectionReport;
  title: string;
  summary: string;

  kpis: KPI[];

  insights: string[];
  warnings: string[];
  recommendations: string[];

  product_performance: PerformanceItem[];
  model_performance: PerformanceItem[];
  component_performance: PerformanceItem[];
  supplier_performance: PerformanceItem[];
  batch_performance: PerformanceItem[];

  defect_type_analysis: DefectTypeAnalysis[];

  daily_production: DailyProduction[];

  data_scope: DataScope;

  data_quality: DataQuality;
  data_processing: DataProcessing;
  analysis_scope?: UnifiedAnalysisResult["analysis_scope"];
  metric_scope?: UnifiedAnalysisResult["metric_scope"];
  confidence_assessment?: UnifiedAnalysisResult["confidence_assessment"];
  anomaly_analysis: AnomalyAnalysis;
  ai_analysis: AIAnalysis;
  unified_analysis?: UnifiedAnalysisResult;
  dataset_classification?: DatasetClassification;
  domain_analyses?: Record<string, AvailableDomainAnalysis>;
  hardware_standards?: HardwareStandardsResult;
  hardware_profile?: HardwareProfile;
  file_profile?: {
    temporal?: {
      has_timestamp: boolean;
      timestamp_columns: string[];
      timezone_status: string;
      timestamped_observation_count: number;
      invalid_timestamp_count: number;
    };
  };
  specialized_hardware_analysis?: SpecializedHardwareAnalysis | null;
  ingestion?: HardwareWorkbookIngestion;
  hardware_workbook_analysis?: HardwareWorkbookAnalysis;
  custom_prompt_response?: string;
  custom_prompt_error?: string;
  custom_prompt_used?: string;
  ai_status?: string;
  ai_error?: string;
  ai_error_code?: number | null;
  analysis_history_id?: number | null;
  analysis_context?: {
    contract_version: string;
    run_id: string;
    orchestrator: {
      id: string;
      version: string;
    };
    source: {
      filename: string;
      sha256: string;
      file_size_bytes: number;
      format: string;
      row_count: number | null;
      column_count: number | null;
      table_count: number | null;
    };
    pipeline: {
      stages: Array<{ id: string; status: "completed" | "not_run" }>;
      analyzer_versions: Record<string, string>;
      ai_status: string;
      evidence_reference_count: number;
    };
  };
};

type ExportSectionKey =
  | "executive_summary"
  | "kpi_overview"
  | "production_analysis"
  | "quality_analysis"
  | "supplier_analysis"
  | "batch_analysis"
  | "defect_analysis"
  | "manufacturing_analytics"
  | "machine_analysis"
  | "material_analysis"
  | "predictive_analysis"
  | "dataset_classification"
  | "ai_insights"
  | "warnings"
  | "recommendations";

function getVisibleDomainAnalyses(
  result: HardwareResult
): Array<[string, AvailableDomainAnalysis]> {
  return Object.entries(result.domain_analyses ?? {}).filter(
    ([domain, analysis]) => {
      if (result.dataset_classification?.analyses[domain]?.ready) {
        return true;
      }
      return Object.values(analysis.metrics).some(
        (metric) => metric.value !== null && metric.value !== ""
      );
    }
  );
}

function hasManufacturingQualityAnalysis(result: HardwareResult): boolean {
  const analyses = result.dataset_classification?.analyses;
  return Boolean(
    result.unified_analysis ||
      analyses?.production?.ready ||
      analyses?.quality?.ready
  );
}

function hasHardwareProfileAnalysis(result: HardwareResult): boolean {
  const profile = result.hardware_profile;
  return Boolean(
    profile &&
      (result.analysis_type === "hardware" ||
        result.analysis_type?.startsWith("hardware_") ||
        profile.hardware_categories.length > 0 ||
        profile.recognized_sensors.length > 0)
  );
}

function hasKpiValue(kpi: KPI | undefined): kpi is KPI {
  return Boolean(
    kpi &&
      kpi.value !== null &&
      kpi.value !== undefined &&
      kpi.value !== ""
  );
}

function canShowManufacturingDeepAnalysis(result: HardwareResult): boolean {
  return Boolean(
    result.dataset_classification?.analyses.production?.ready ||
      result.analysis_type === "hardware_standards_test_suite"
  );
}

const EXPORT_SECTION_LABELS: Array<{
  key: ExportSectionKey;
  label: string;
}> = [
  { key: "executive_summary", label: "Tóm tắt và phạm vi dữ liệu" },
  { key: "kpi_overview", label: "KPI tổng quan" },
  { key: "production_analysis", label: "Sản xuất, sản phẩm, model, linh kiện" },
  { key: "quality_analysis", label: "Chất lượng và chất lượng dữ liệu" },
  { key: "supplier_analysis", label: "Nhà cung cấp" },
  { key: "batch_analysis", label: "Lô sản xuất" },
  { key: "defect_analysis", label: "Phân loại lỗi" },
  { key: "manufacturing_analytics", label: "Phân tích hợp nhất" },
  { key: "machine_analysis", label: "Máy móc" },
  { key: "material_analysis", label: "Vật liệu" },
  { key: "predictive_analysis", label: "Dự báo" },
  { key: "dataset_classification", label: "Nhận diện dữ liệu" },
  { key: "ai_insights", label: "Nhận định AI" },
  { key: "warnings", label: "Cảnh báo và giới hạn" },
  { key: "recommendations", label: "Khuyến nghị" },
];

function getAvailableExportSections(
  data: HardwareResult
): ExportSectionKey[] {
  const sections: ExportSectionKey[] = ["executive_summary"];
  const hasRows = (value: unknown) =>
    Array.isArray(value) && value.length > 0;
  if (data.kpis.some(hasKpiValue)) sections.push("kpi_overview");
  if (
    hasRows(data.daily_production) ||
    hasRows(data.product_performance) ||
    hasRows(data.model_performance) ||
    hasRows(data.component_performance)
  ) {
    sections.push("production_analysis");
  }
  if (
    data.data_scope.has_defect_data ||
    (typeof data.data_quality.quality_score === "number" &&
      data.data_quality.quality_score >= 0)
  ) {
    sections.push("quality_analysis");
  }
  if (hasRows(data.supplier_performance)) sections.push("supplier_analysis");
  if (hasRows(data.batch_performance)) sections.push("batch_analysis");
  if (hasRows(data.defect_type_analysis)) sections.push("defect_analysis");
  if (data.unified_analysis) sections.push("manufacturing_analytics");
  const visibleDomains = new Set(
    getVisibleDomainAnalyses(data).map(([domain]) => domain)
  );
  if (visibleDomains.has("machine")) sections.push("machine_analysis");
  if (visibleDomains.has("material")) sections.push("material_analysis");
  if (visibleDomains.has("predictive")) sections.push("predictive_analysis");
  if (data.dataset_classification) sections.push("dataset_classification");
  if (hasRows(data.insights) || data.ai_analysis) sections.push("ai_insights");
  if (hasRows(data.warnings)) sections.push("warnings");
  if (hasRows(data.recommendations)) sections.push("recommendations");
  return sections;
}

type HardwareAnalysisJob = {
  id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  stage: string;
  progress: number;
  error_message?: string | null;
  result_data?: HardwareResult;
};

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "";

const JOB_STAGE_LABELS: Record<string, string> = {
  queued: "Đang chờ worker",
  starting: "Đang khởi tạo",
  reading_file: "Đang đọc và kiểm tra file",
  calculating_kpis: "Đang tính KPI và phân tích dữ liệu",
  generating_ai_explanation: "Đang tạo diễn giải AI",
  retry_wait: "Đang chờ tự động thử lại",
  completed: "Phân tích hoàn tất",
  failed: "Phân tích thất bại",
};

type ComparedModel = {
  name: string;
  production: number;
  defects: number;
  defect_rate: number | null;
  downtime: number;
  rows_used_for_kpi: number;
  invalid_rows_excluded: number;
};

type ProductionHardwareComparison = {
  analysis_type?: "hardware_comparison";
  models: {
    model_a: ComparedModel;
    model_b: ComparedModel;
  };
  model_results: ComparedModel[];
  selected_models: string[];
  comparisons: Array<{
    model_a: string;
    model_b: string;
    differences: {
      production: number;
      defects: number;
      defect_rate_percentage_points: number | null;
      downtime: number;
    };
    rate_comparison_status: "available" | "insufficient_production";
  }>;
  differences: {
    production: number;
    defects: number;
    defect_rate_percentage_points: number | null;
    downtime: number;
  };
  rate_comparison_status: "available" | "insufficient_production";
  higher_defect_rate_model: string | null;
  ai_analysis: {
    summary: string;
    investigation_points: string[];
  } | null;
  ai_status: "available" | "unavailable";
  ai_error?: string;
};

type HardwareInventoryComparison = {
  analysis_type: "hardware_inventory_comparison";
  comparison_scope: string;
  model_column: string;
  selected_models: string[];
  model_results: Array<{
    name: string;
    record_count: number;
    records: Array<{
      source_row: number;
      attributes: Record<string, unknown>;
    }>;
  }>;
  comparisons: Array<{
    model_a: string;
    model_b: string;
    differences: Array<{
      attribute: string;
      model_a_values: unknown[];
      model_b_values: unknown[];
    }>;
  }>;
  summary: string;
  limitations: string[];
  ai_analysis: null;
  ai_status: "not_requested";
};

type HardwareComparison =
  | ProductionHardwareComparison
  | HardwareInventoryComparison;

function isHardwareComparison(value: unknown): value is HardwareComparison {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return false;
  }

  if (
    "analysis_type" in value &&
    value.analysis_type === "hardware_inventory_comparison"
  ) {
    return (
      "model_results" in value &&
      Array.isArray(value.model_results) &&
      "comparisons" in value &&
      Array.isArray(value.comparisons) &&
      "model_column" in value &&
      typeof value.model_column === "string"
    );
  }

  return (
    "models" in value &&
    "model_results" in value &&
    Array.isArray(value.model_results) &&
    "comparisons" in value &&
    Array.isArray(value.comparisons) &&
    "differences" in value &&
    typeof value.differences === "object" &&
    value.differences !== null &&
    "ai_status" in value &&
    (value.ai_status === "available" || value.ai_status === "unavailable")
  );
}

type MultiFileReport = {
  filename: string;
  status: string;
  rows_read: number;
  rows_merged?: number;
  rows_skipped?: number;
  rows_with_warnings?: number;
  rows_valid_for_kpi?: Record<"production" | "defects" | "defect_rate" | "downtime", number>;
  rows_excluded_from_analysis?: Record<
    "production" | "defects" | "defect_rate" | "downtime" | "time_series",
    number
  >;
  invalid_dates: number;
  invalid_numeric_values: number;
  negative_values: number;
  missing_required_columns: string[];
  warnings?: string[];
  error?: string;
};

type HardwareMultiFileMetrics = {
  hardware_records: number;
  test_cases_executed: number;
  test_cases_correct: number;
  test_cases_evaluated: number;
  test_suite_score_percentage: number | null;
  detected_standards: string[];
  hardware_domains: string[];
};

type HardwareMultiFileReport = {
  filename: string;
  status: string;
  row_count: number;
  analysis_type: string | null;
  summary: string;
  metrics?: Partial<HardwareMultiFileMetrics>;
  warnings?: string[];
  error?: string;
};

type HardwareMultiFileResult = {
  analysis_type: "hardware_multi_file";
  status: string;
  summary: string;
  merge_note: string;
  files_processed: number;
  files_analyzed: number;
  files_failed: number;
  files_incompatible: number;
  hardware_records_analyzed: number;
  test_cases_executed: number;
  dataset_id: null;
  file_analyses: HardwareMultiFileReport[];
};

type ManufacturingMultiFileResult = {
  analysis_type: "manufacturing_multi_file";
  status: string;
  files_processed: number;
  files_valid: number;
  files_with_warnings: number;
  files_failed: number;
  files_merged: number;
  files_skipped: number;
  total_rows_before_merge: number;
  total_rows_after_merge: number;
  rows_merged: number;
  rows_skipped: number;
  rows_with_warnings: number;
  rows_valid_for_kpi: Record<
    "production" | "defects" | "defect_rate" | "downtime",
    number
  >;
  rows_excluded_from_analysis: Record<
    "production" | "defects" | "defect_rate" | "downtime" | "time_series",
    number
  >;
  duplicate_rows_detected: number;
  dataset_id: string | null;
  dataset_cache_ttl_seconds: number | null;
  file_reports: MultiFileReport[];
};

type MultiFileResult =
  | HardwareMultiFileResult
  | ManufacturingMultiFileResult;

type TrendMetric =
  | "production"
  | "defects"
  | "defect_rate"
  | "downtime";

type TrendDirection =
  | "increasing"
  | "decreasing"
  | "unchanged"
  | "fluctuating"
  | "insufficient_data";

type TrendSeriesPoint = {
  period_start: string;
  period_end: string;
  production: number;
  defects: number;
  defect_rate: number | null;
  downtime: number;
  rows_in_period: number;
  rows_used: number;
  rows_excluded: number;
  records_used: Record<TrendMetric, number>;
  records_excluded: Record<TrendMetric, number>;
};

type TrendPeriodChange = {
  previous_period_start: string;
  period_start: string;
  missing_periods_between: number;
  production_delta: number;
  production_change_percent: number | null;
  defects_delta: number;
  defects_change_percent: number | null;
  defect_rate_delta_percentage_points: number | null;
  downtime_delta: number;
  downtime_change_percent: number | null;
};

type TrendDimensionName = "Model" | "Supplier" | "Batch";

type TrendDimensionGroup = {
  name: string;
  total_production: number;
  time_series: TrendSeriesPoint[];
  period_changes: TrendPeriodChange[];
};

type TrendDimensionResult = {
  ranking_metric: "total_production_desc";
  group_limit: number;
  groups_returned: number;
  groups_omitted: number;
  groups: TrendDimensionGroup[];
};

type TrendAnomaly = {
  type: string;
  severity: string;
  previous_period_start: string;
  period_start: string;
  message: string;
  observed_change_percent?: number;
  observed_change_percentage_points?: number;
};

type TrendEvidence = {
  evidence_kind?: string;
  type: string;
  metric?: string;
  period_start?: string;
  period_end?: string;
  direction?: TrendDirection;
  first_period_value?: number | null;
  last_period_value?: number | null;
  absolute_change?: number | null;
  change_percent?: number | null;
  change_percentage_points?: number | null;
  previous_period_start?: string;
  production_delta?: number;
  production_change_percent?: number | null;
  defects_delta?: number;
  defects_change_percent?: number | null;
  defect_rate_delta_percentage_points?: number | null;
  downtime_delta?: number;
  downtime_change_percent?: number | null;
  observed_change_percent?: number;
  observed_change_percentage_points?: number;
  message?: string;
};

type TrendAIAnalysis = {
  title: string;
  summary: string;
  summary_evidence_ids: string[];
  trend_interpretation: {
    metric: TrendMetric;
    direction: TrendDirection;
    observation: string;
    evidence_ids: string[];
  }[];
  risk_areas: {
    area: string;
    priority: "low" | "medium" | "high" | "critical";
    reason: string;
    evidence_ids: string[];
  }[];
  recommended_actions: {
    action: string;
    purpose: string;
    action_type: "inspection" | "investigation" | "corrective";
    priority: "low" | "medium" | "high" | "critical";
    evidence_ids: string[];
  }[];
  limitations: string[];
  evidence: Record<string, TrendEvidence>;
};

type HardwareTrendResult = {
  status: string;
  granularity: "day" | "week" | "month";
  week_definition: string | null;
  requested_range: {
    start_date: string | null;
    end_date: string | null;
  };
  summary: {
    periods_count: number;
    first_period_start: string | null;
    last_period_start: string | null;
    rows_in_range: number;
    rows_used: number;
    rows_excluded: number;
    rows_outside_requested_range: number;
    invalid_date_rows: number;
    missing_date_rows: number;
    records_used: Record<TrendMetric, number>;
    records_excluded: Record<TrendMetric, number>;
    invalid_numeric_values: Record<string, number>;
    missing_numeric_values: Record<string, number>;
    totals: {
      production: number;
      defects: number;
      defect_rate: number | null;
      downtime: number;
    };
    overall_trends: Record<
      TrendMetric,
      {
        direction: TrendDirection;
        first_period_value: number | null;
        last_period_value: number | null;
        absolute_change: number | null;
        change_percent: number | null;
        change_percentage_points: number | null;
      }
    >;
  };
  time_series: TrendSeriesPoint[];
  period_changes: TrendPeriodChange[];
  dimension_trends: Partial<Record<TrendDimensionName, TrendDimensionResult>>;
  anomalies: TrendAnomaly[];
  anomaly_thresholds: Record<string, number | string>;
  warnings: string[];
  ai_analysis: TrendAIAnalysis | null;
  ai_status: "available" | "unavailable";
  ai_error?: string;
};

type InterventionMetricComparison = {
  before: number | null;
  after: number | null;
  change_absolute: number | null;
  change_percent: number | null;
  change_absolute_percentage_points?: number | null;
  unit: string;
};

type HardwareInterventionResult = {
  title: string;
  summary: string;
  conclusion:
    | "improved"
    | "not_improved"
    | "mixed_result"
    | "insufficient_data";
  conclusion_reason: string;
  model: string | null;
  periods: {
    before: {
      start_date: string;
      end_date: string;
      days: number;
      rows_in_range: number;
      totals: {
        production: number | null;
        defects: number | null;
        defect_rate: number | null;
        downtime: number | null;
      };
    };
    after: {
      start_date: string;
      end_date: string;
      days: number;
      rows_in_range: number;
      totals: {
        production: number | null;
        defects: number | null;
        defect_rate: number | null;
        downtime: number | null;
      };
    };
  };
  metrics: {
    production: InterventionMetricComparison & {
      per_day: InterventionMetricComparison;
    };
    defects: InterventionMetricComparison;
    defect_rate: InterventionMetricComparison;
    downtime: InterventionMetricComparison & {
      per_day: InterventionMetricComparison;
    };
  };
  data_quality: {
    status: "complete" | "partial";
    warnings: string[];
  };
  warnings: string[];
  operational_warnings: string[];
  ai_explanation: {
    summary: string;
    investigation_points: string[];
  } | null;
  ai_status: "available" | "unavailable" | "not_requested";
  ai_error?: string;
};

type InterventionMetricCardProps = {
  label: string;
  metric: InterventionMetricComparison;
  percentPoints?: boolean;
};

function formatInterventionValue(
  value: number | null,
  unit: string
): string {
  if (value === null) {
    return "Không đủ dữ liệu";
  }
  return `${value.toLocaleString("vi-VN", {
    maximumFractionDigits: 2,
  })} ${unit}`.trim();
}

function InterventionMetricCard({
  label,
  metric,
  percentPoints = false,
}: InterventionMetricCardProps) {
  const change = percentPoints
    ? metric.change_absolute_percentage_points
    : metric.change_absolute;
  const changeUnit = percentPoints ? "điểm %" : metric.unit;

  return (
    <article className="intervention-metric-card">
      <strong>{label}</strong>
      <div className="intervention-metric-values">
        <span>
          <small>Trước</small>
          {formatInterventionValue(metric.before, metric.unit)}
        </span>
        <span>
          <small>Sau</small>
          {formatInterventionValue(metric.after, metric.unit)}
        </span>
      </div>
      <div className="intervention-metric-change">
        <span>
          Thay đổi: {formatInterventionValue(change ?? null, changeUnit)}
        </span>
        <span>
          {metric.change_percent === null
            ? "Không tính được phần trăm"
            : `${metric.change_percent > 0 ? "+" : ""}${metric.change_percent.toLocaleString(
                "vi-VN",
                { maximumFractionDigits: 2 }
              )}%`}
        </span>
      </div>
    </article>
  );
}

function HardwareInterventionDashboard({
  result,
}: {
  result: HardwareInterventionResult;
}) {
  const conclusionLabels = {
    improved: "Có dấu hiệu cải thiện",
    not_improved: "Chưa cải thiện",
    mixed_result: "Kết quả hỗn hợp",
    insufficient_data: "Chưa đủ dữ liệu",
  } as const;

  return (
    <section className="intervention-dashboard" aria-live="polite">
      <div className="intervention-result-heading">
        <div>
          <span className="history-section-index">03 / EVALUATION</span>
          <h3>{result.title}</h3>
          <p>{result.summary}</p>
        </div>
        <span
          className={`intervention-conclusion intervention-conclusion-${result.conclusion}`}
        >
          {conclusionLabels[result.conclusion]}
        </span>
      </div>

      <div className="intervention-period-grid">
        {(
          [
            ["Trước can thiệp", result.periods.before],
            ["Sau can thiệp", result.periods.after],
          ] as const
        ).map(([label, period]) => (
          <article className="intervention-period" key={label}>
            <strong>{label}</strong>
            <span>
              {period.start_date} — {period.end_date} ({period.days} ngày)
            </span>
            <small>
              {period.rows_in_range.toLocaleString("vi-VN")} bản ghi phù hợp
            </small>
          </article>
        ))}
      </div>

      <div className="intervention-metric-grid">
        <InterventionMetricCard
          label="Tỷ lệ lỗi"
          metric={result.metrics.defect_rate}
          percentPoints
        />
        <InterventionMetricCard
          label="Số lỗi"
          metric={result.metrics.defects}
        />
        <InterventionMetricCard
          label="Tổng sản lượng"
          metric={result.metrics.production}
        />
        <InterventionMetricCard
          label="Sản lượng mỗi ngày"
          metric={result.metrics.production.per_day}
        />
        <InterventionMetricCard
          label="Tổng downtime"
          metric={result.metrics.downtime}
        />
        <InterventionMetricCard
          label="Downtime mỗi ngày"
          metric={result.metrics.downtime.per_day}
        />
      </div>

      <div className="intervention-quality">
        <strong>
          Chất lượng dữ liệu:{" "}
          {result.data_quality.status === "complete" ? "Đầy đủ" : "Một phần"}
        </strong>
        <span>Mã kết luận: {result.conclusion_reason}</span>
        {result.data_quality.warnings.length > 0 && (
          <ul>
            {result.data_quality.warnings.map((warning, index) => (
              <li key={`${index}-${warning}`}>{warning}</li>
            ))}
          </ul>
        )}
        {result.operational_warnings.length > 0 && (
          <>
            <strong>Biến động vận hành</strong>
            <ul>
              {result.operational_warnings.map((warning, index) => (
                <li key={`${index}-${warning}`}>{warning}</li>
              ))}
            </ul>
          </>
        )}
      </div>

      {result.ai_explanation && (
        <div className="intervention-ai">
          <strong>Diễn giải hỗ trợ từ Gemini</strong>
          <p>{result.ai_explanation.summary}</p>
          {result.ai_explanation.investigation_points.length > 0 && (
            <ul>
              {result.ai_explanation.investigation_points.map(
                (point, index) => (
                  <li key={`${index}-${point}`}>{point}</li>
                )
              )}
            </ul>
          )}
        </div>
      )}
      {result.ai_status === "unavailable" && (
        <p className="intervention-ai-unavailable">
          {result.ai_error ??
            "Gemini hiện không khả dụng; các chỉ số và kết luận do Python tính vẫn được giữ nguyên."}
        </p>
      )}
    </section>
  );
}

const homeFeatures = [
  {
    kind: "data",
    category: "01 · DỮ LIỆU",
    title: "Làm rõ dữ liệu trước khi ra quyết định",
    description:
      "Tải CSV, Excel, PDF hoặc Word để kiểm tra cột thiếu, bản ghi trùng và giá trị bất thường trước khi xem KPI. Bảng nằm trong ảnh có thể được trích xuất bằng Gemini khi backend được cấu hình.",
  },
  {
    kind: "dashboard",
    category: "02 · PHÂN TÍCH",
    title: "Nối KPI, xu hướng và góc nhìn vận hành",
    description:
      "Theo dõi sản lượng, tỷ lệ lỗi, downtime và các chỉ số sản xuất trong cùng một quy trình. So sánh theo ngày, model, lô hoặc nhóm dữ liệu sẵn có để tìm điểm cần kiểm tra.",
  },
  {
    kind: "history",
    category: "03 · THEO DÕI",
    title: "Lưu kết quả để tiếp tục cải tiến",
    description:
      "Mở lại lịch sử, quản lý báo cáo và đối chiếu KPI trước–sau can thiệp. Kết quả được trình bày cùng phạm vi dữ liệu và giới hạn phân tích để đội ngũ dễ xác minh.",
  },
] as const;

const homeUseCases = [
  {
    kind: "production",
    category: "01 · SẢN LƯỢNG",
    title: "Theo dõi sản lượng và nhịp vận hành",
    description:
      "Nhìn biến động sản lượng theo ngày, so sánh với kế hoạch và xác định giai đoạn cần xem xét thêm; đây là phân tích dữ liệu lịch sử, không phải cam kết hoàn thành đơn hàng.",
  },
  {
    kind: "quality",
    category: "02 · CHẤT LƯỢNG",
    title: "Tìm nơi tỷ lệ lỗi tập trung",
    description:
      "Đối chiếu lỗi theo model, linh kiện, nhà cung cấp hoặc lô sản xuất để khoanh vùng vấn đề và cung cấp số liệu cho bước kiểm tra tiếp theo.",
  },
  {
    kind: "equipment",
    category: "03 · THIẾT BỊ",
    title: "Nhận diện tín hiệu downtime",
    description:
      "Theo dõi thời gian dừng và tín hiệu lỗi theo thiết bị, xem thời điểm biến động và ưu tiên máy cần kiểm tra. Tín hiệu thống kê không tự chứng minh nguyên nhân.",
  },
  {
    kind: "materials",
    category: "04 · VẬT LIỆU",
    title: "Đối chiếu nhu cầu với tồn kho",
    description:
      "So sánh lượng vật liệu hiện có với nhu cầu dự kiến để phát hiện tín hiệu có thể thiếu hụt, sau đó xác minh lại định mức và dữ liệu kho.",
  },
  {
    kind: "improvement",
    category: "05 · CẢI TIẾN",
    title: "Đo lường thay đổi trước và sau",
    description:
      "So sánh sản lượng, lỗi và downtime giữa hai giai đoạn để đánh giá kết quả can thiệp dựa trên dữ liệu, không thay thế cho đánh giá nhân quả.",
  },
] as const;

export default function Home() {
  const router = useRouter();
  const [isAuthenticated, setIsAuthenticated] = useState<boolean | null>(null);
  const [selectedFile, setSelectedFile] =
    useState<File | null>(null);

  const [accessiblePlants, setAccessiblePlants] =
    useState<AccessiblePlant[]>([]);

  const [exportOrganizations, setExportOrganizations] =
    useState<ExportOrganization[]>([]);

  const [exportFactories, setExportFactories] =
    useState<ExportFactory[]>([]);

  const [directExportEnabled, setDirectExportEnabled] =
    useState(false);

  const [exportOrganizationId, setExportOrganizationId] =
    useState("");

  const [exportPlantId, setExportPlantId] =
    useState("");

  const [exportScopeLoading, setExportScopeLoading] =
    useState(true);

  const [exportScopeError, setExportScopeError] =
    useState("");

  const [selectedPlantId, setSelectedPlantId] =
    useState("");

  const [plantLoadError, setPlantLoadError] =
    useState("");

  const [customPrompt, setCustomPrompt] =
    useState("");

  const [result, setResult] =
    useState<HardwareResult | null>(null);

  const [loading, setLoading] =
    useState(false);

  const [analysisProgress, setAnalysisProgress] =
    useState<number | null>(null);

  const [analysisStage, setAnalysisStage] =
    useState("queued");

  const [analysisJobId, setAnalysisJobId] =
    useState("");

  const [error, setError] =
    useState("");

  const [exportingFormat, setExportingFormat] =
    useState<"pdf" | "xlsx" | null>(null);

  const [selectedExportSections, setSelectedExportSections] =
    useState<ExportSectionKey[]>([]);

  const [exportError, setExportError] =
    useState("");

  const [selectedModels, setSelectedModels] = useState<string[]>([]);
  const [manualComparisonModels, setManualComparisonModels] = useState("");
  const [comparisonPage, setComparisonPage] = useState(0);

  const [comparison, setComparison] =
    useState<HardwareComparison | null>(null);

  const [comparisonLoading, setComparisonLoading] =
    useState(false);

  const [comparisonError, setComparisonError] =
    useState("");

  const [multipleFiles, setMultipleFiles] =
    useState<File[]>([]);

  const [multipleLoading, setMultipleLoading] =
    useState(false);

  const [multipleError, setMultipleError] =
    useState("");

  const [multipleResult, setMultipleResult] =
    useState<MultiFileResult | null>(null);

  const [trendGranularity, setTrendGranularity] =
    useState<"day" | "week" | "month">("day");

  const [trendStartDate, setTrendStartDate] =
    useState("");

  const [trendEndDate, setTrendEndDate] =
    useState("");

  const [trendLoading, setTrendLoading] =
    useState(false);

  const [trendError, setTrendError] =
    useState("");

  const [trendResult, setTrendResult] =
    useState<HardwareTrendResult | null>(null);

  const [interventionBeforeStart, setInterventionBeforeStart] = useState("");
  const [interventionBeforeEnd, setInterventionBeforeEnd] = useState("");
  const [interventionAfterStart, setInterventionAfterStart] = useState("");
  const [interventionAfterEnd, setInterventionAfterEnd] = useState("");
  const [interventionModel, setInterventionModel] = useState("");
  const [interventionLoading, setInterventionLoading] = useState(false);
  const [interventionError, setInterventionError] = useState("");
  const [interventionResult, setInterventionResult] =
    useState<HardwareInterventionResult | null>(null);

  const protectedToolsStatus =
    isAuthenticated === null
      ? "ĐANG KIỂM TRA"
      : isAuthenticated
        ? "SẴN SÀNG"
        : "CẦN ĐĂNG NHẬP";
  const protectedToolsStatusClass =
    isAuthenticated === null
      ? "capability-status-checking"
      : isAuthenticated
        ? "capability-status-ready"
        : "capability-status-auth-required";
  const exportablePlants = accessiblePlants.filter((plant) => {
    const factory = exportFactories.find(
      (item) => item.id === plant.factory_id
    );
    return factory?.organization_id === Number(exportOrganizationId);
  });

  useEffect(() => {
    function syncAuthentication() {
      setIsAuthenticated(hasAuthToken());
    }

    syncAuthentication();
    window.addEventListener(AUTH_CHANGED_EVENT, syncAuthentication);
    window.addEventListener("storage", syncAuthentication);
    return () => {
      window.removeEventListener(AUTH_CHANGED_EVENT, syncAuthentication);
      window.removeEventListener("storage", syncAuthentication);
    };
  }, []);

  useEffect(() => {
    if (!isAuthenticated) {
      return;
    }

    let active = true;

    const loadExportOptions = async () => {
      const [organizationsResponse, factoriesResponse, plantsResponse] =
        await Promise.all([
          apiFetch(`${API_BASE_URL}/api/monitoring/organizations`, {
            cache: "no-store",
          }),
          apiFetch(`${API_BASE_URL}/api/monitoring/factories`, {
            cache: "no-store",
          }),
          apiFetch(`${API_BASE_URL}/api/monitoring/plants`, {
            cache: "no-store",
          }),
        ]);
      if (
        !organizationsResponse.ok ||
        !factoriesResponse.ok ||
        !plantsResponse.ok
      ) {
        throw new Error("Không thể tải danh sách Organization và Plant.");
      }

      const [organizations, factories, plants] = await Promise.all([
        organizationsResponse.json() as Promise<ExportOrganization[]>,
        factoriesResponse.json() as Promise<ExportFactory[]>,
        plantsResponse.json() as Promise<AccessiblePlant[]>,
      ]);
      const settingsResponse = await apiFetch(
        `${API_BASE_URL}/api/reports/export-settings`,
        { cache: "no-store" }
      );
      let exportEnabled = false;
      if (settingsResponse.ok) {
        const settings = await settingsResponse.json();
        exportEnabled = settings.direct_export_enabled === true;
      }

      if (active) {
        setExportOrganizations(organizations);
        setExportFactories(factories);
        setAccessiblePlants(plants);
        setDirectExportEnabled(exportEnabled);
        setExportScopeError("");
      }
    };

    void loadExportOptions()
      .catch((cause: Error) => {
        if (active) {
          setExportScopeError(cause.message);
          setPlantLoadError(cause.message);
        }
      })
      .finally(() => {
        if (active) {
          setExportScopeLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [isAuthenticated]);

  // --------------------------------
  // File
  // --------------------------------

  const handleFileChange = (file?: File) => {
    if (!file) {
      return;
    }

    const extension =
      "." +
      file.name
        .split(".")
        .pop()
        ?.toLowerCase();

    if (
      !SUPPORTED_HARDWARE_FILE_EXTENSIONS.includes(
        extension || ""
      )
    ) {
      setError(
        "Chỉ hỗ trợ CSV, XLSX, JSON, XML, TXT, LOG, HTML, PDF, DOCX, ảnh, Parquet hoặc Prometheus."
      );
      return;
    }

    if (
      file.size >
      10 * 1024 * 1024
    ) {
      setError(
        "File không được vượt quá 10MB."
      );
      return;
    }

    setSelectedFile(file);
    setResult(null);
    setExportError("");
    setComparison(null);
    setComparisonPage(0);
    setSelectedModels([]);
    setManualComparisonModels("");
    setError("");
    setComparisonError("");
  };

  const handleMultipleFilesChange = (files: File[]) => {
    const unsupportedFile = files.find((file) => {
      const extension = "." + file.name.split(".").pop()?.toLowerCase();
      return ![".csv", ".xlsx"].includes(extension);
    });

    if (unsupportedFile) {
      setMultipleError(
        `${unsupportedFile.name}: chỉ hỗ trợ file CSV hoặc XLSX.`
      );
      return;
    }

    const oversizedFile = files.find(
      (file) => file.size > 10 * 1024 * 1024
    );
    if (oversizedFile) {
      setMultipleError(
        `${oversizedFile.name}: file không được vượt quá 10MB.`
      );
      return;
    }

    setMultipleFiles(files);
    setMultipleResult(null);
    setTrendResult(null);
    setInterventionResult(null);
    setTrendError("");
    setInterventionError("");
    setMultipleError(
      files.length > 10
        ? "Chỉ hỗ trợ tối đa 10 file mỗi lần."
        : files.length === 1
          ? "Cần chọn ít nhất hai file để phân tích."
          : ""
    );
  };

  const handleAnalyzeMultiple = async () => {
    if (multipleFiles.length < 2 || multipleFiles.length > 10) {
      setMultipleError(
        "Vui lòng chọn từ 2 đến 10 file CSV hoặc XLSX để phân tích."
      );
      return;
    }

    setMultipleLoading(true);
    setMultipleError("");
    setTrendError("");
    setMultipleResult(null);
    setTrendResult(null);
    setInterventionError("");
    setInterventionResult(null);

    try {
      const formData = new FormData();
      multipleFiles.forEach((file) => {
        formData.append("files", file);
      });

      const response = await apiFetch(
        "/api/hardware/analyze-multiple",
        {
          method: "POST",
          body: formData,
        }
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : "Không thể phân tích các file."
        );
      }

      setMultipleResult(data as MultiFileResult);
      window.setTimeout(() => {
        document.getElementById("multi-file-dashboard")?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      }, 100);
    } catch (error) {
      console.error(error);
      setMultipleError(
        error instanceof Error
          ? error.message
          : "Đã xảy ra lỗi khi xử lý nhiều file."
      );
    } finally {
      setMultipleLoading(false);
    }
  };

  const handleAnalyzeTrends = async () => {
    if (!multipleResult?.dataset_id) {
      setTrendError(
        "Không có dataset hợp lệ để phân tích. Hãy tải lên và gộp lại các file."
      );
      return;
    }

    if (
      trendStartDate &&
      trendEndDate &&
      trendStartDate > trendEndDate
    ) {
      setTrendError("Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.");
      return;
    }

    setTrendLoading(true);
    setTrendError("");
    setTrendResult(null);

    try {
      const response = await apiFetch(
        "/api/hardware/trends",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            dataset_id: multipleResult.dataset_id,
            granularity: trendGranularity,
            ...(trendStartDate ? { start_date: trendStartDate } : {}),
            ...(trendEndDate ? { end_date: trendEndDate } : {}),
          }),
        }
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : "Không thể phân tích xu hướng."
        );
      }

      setTrendResult(data as HardwareTrendResult);
    } catch (error) {
      console.error(error);
      setTrendError(
        error instanceof Error
          ? error.message
          : "Đã xảy ra lỗi khi phân tích xu hướng."
      );
    } finally {
      setTrendLoading(false);
    }
  };

  const handleEvaluateIntervention = async () => {
    if (!multipleResult?.dataset_id) {
      setInterventionError(
        "Không có dataset hợp lệ để đánh giá. Hãy tải lên và gộp lại các file."
      );
      return;
    }

    if (
      !interventionBeforeStart ||
      !interventionBeforeEnd ||
      !interventionAfterStart ||
      !interventionAfterEnd
    ) {
      setInterventionError("Vui lòng chọn đầy đủ ngày cho cả hai khoảng.");
      return;
    }

    if (interventionBeforeStart > interventionBeforeEnd) {
      setInterventionError(
        "Ngày bắt đầu kỳ trước phải nhỏ hơn hoặc bằng ngày kết thúc."
      );
      return;
    }
    if (interventionAfterStart > interventionAfterEnd) {
      setInterventionError(
        "Ngày bắt đầu kỳ sau phải nhỏ hơn hoặc bằng ngày kết thúc."
      );
      return;
    }
    if (interventionBeforeEnd >= interventionAfterStart) {
      setInterventionError(
        "Khoảng trước can thiệp phải kết thúc trước khoảng sau can thiệp."
      );
      return;
    }

    setInterventionLoading(true);
    setInterventionError("");
    setInterventionResult(null);

    try {
      const response = await apiFetch(
        "/api/hardware/evaluate-intervention",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            dataset_id: multipleResult.dataset_id,
            before_start_date: interventionBeforeStart,
            before_end_date: interventionBeforeEnd,
            after_start_date: interventionAfterStart,
            after_end_date: interventionAfterEnd,
            ...(interventionModel.trim()
              ? { model: interventionModel.trim() }
              : {}),
          }),
        }
      );
      const data: unknown = await response.json();

      if (!response.ok) {
        const detail =
          typeof data === "object" &&
          data !== null &&
          "detail" in data &&
          typeof data.detail === "string"
            ? data.detail
            : "Không thể đánh giá hiệu quả can thiệp.";
        throw new Error(detail);
      }

      setInterventionResult(data as HardwareInterventionResult);
      window.setTimeout(() => {
        document.getElementById("hardware-intervention-result")?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      }, 100);
    } catch (error) {
      console.error("Hardware intervention evaluation failed:", error);
      setInterventionError(
        error instanceof Error
          ? error.message
          : "Đã xảy ra lỗi khi đánh giá can thiệp."
      );
    } finally {
      setInterventionLoading(false);
    }
  };

  const handleClearMultiple = () => {
    setMultipleFiles([]);
    setMultipleResult(null);
    setMultipleError("");
    setTrendResult(null);
    setTrendError("");
    setTrendStartDate("");
    setTrendEndDate("");
    setInterventionBeforeStart("");
    setInterventionBeforeEnd("");
    setInterventionAfterStart("");
    setInterventionAfterEnd("");
    setInterventionModel("");
    setInterventionResult(null);
    setInterventionError("");

  };

  // --------------------------------
  // Analyze
  // --------------------------------

  const handleSubmit = async (
    event: FormEvent<HTMLFormElement>
  ) => {
    event.preventDefault();

    if (!selectedFile) {
      setError(
        "Vui lòng chọn file dữ liệu."
      );
      return;
    }

    setLoading(true);
    setAnalysisProgress(0);
    setAnalysisStage("queued");
    setAnalysisJobId("");
    setError("");
    setResult(null);
    setExportError("");

    try {
      const formData =
        new FormData();

      formData.append(
        "file",
        selectedFile
      );
      formData.append("custom_prompt", customPrompt);
      if (selectedPlantId) {
        formData.append("plant_id", selectedPlantId);
      }

      const enqueueResponse =
        await apiFetch(
          `${API_BASE_URL}/api/hardware/jobs`,
          {
            method: "POST",
            body: formData,
          }
        );

      if (!enqueueResponse.ok) {
        let message =
          "Không thể đưa file vào hàng đợi phân tích.";

        try {
          const data = await enqueueResponse.json();

          if (data.detail) {
            message = data.detail;
          }
        } catch {
          // Ignore
        }

        throw new Error(message);
      }

      let job: HardwareAnalysisJob =
        await enqueueResponse.json();
      setAnalysisJobId(job.id);
      setAnalysisProgress(job.progress);
      setAnalysisStage(job.stage);
      const deadline = Date.now() + 30 * 60 * 1000;

      while (job.status === "queued" || job.status === "running") {
        if (Date.now() >= deadline) {
          throw new Error(
            `Tác vụ ${job.id} vẫn đang xử lý ở nền. Hãy lưu mã tác vụ để tra cứu trạng thái.`
          );
        }
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
        const statusResponse = await apiFetch(
          `${API_BASE_URL}/api/hardware/jobs/${job.id}`,
          { cache: "no-store" }
        );
        if (!statusResponse.ok) {
          throw new Error(
            "Không thể cập nhật trạng thái tác vụ. Vui lòng thử tải lại trang."
          );
        }
        job = await statusResponse.json();
        setAnalysisProgress(job.progress);
        setAnalysisStage(job.stage);
      }

      if (job.status === "failed") {
        throw new Error(
          job.error_message ?? "Không thể hoàn tất phân tích file."
        );
      }
      if (!job.result_data) {
        throw new Error(
          "Tác vụ đã kết thúc nhưng không có kết quả phân tích."
        );
      }

      const data = job.result_data;
      setResult(data);
      setSelectedExportSections(getAvailableExportSections(data));
      setAnalysisProgress(100);
      setAnalysisStage("completed");
      const availableModels = Array.from(
        new Set(
          data.model_performance
            .map((item) => item.model)
            .filter(
              (model): model is string =>
                Boolean(model && model !== "Không xác định")
            )
        )
      );
      setSelectedModels(availableModels.slice(0, 2));

      setTimeout(() => {
        document
          .getElementById(
            "dashboard"
          )
          ?.scrollIntoView({
            behavior: "smooth",
            block: "start",
          });
      }, 100);
    } catch (error) {
      console.error(error);

      if (error instanceof Error) {
        setError(error.message);
      } else {
        setError(
          "Đã xảy ra lỗi không xác định."
        );
      }
    } finally {
      setLoading(false);
    }
  };

  const handleCompare = async (modelsToCompare = selectedModels) => {
    if (!selectedFile) {
      setComparisonError(
        "Vui lòng chọn file dữ liệu để so sánh model."
      );
      return;
    }

    if (modelsToCompare.length < 2) {
      setComparisonError("Vui lòng chọn ít nhất hai model.");
      return;
    }

    setComparisonLoading(true);
    setComparisonError("");
    setComparison(null);
    setComparisonPage(0);

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      modelsToCompare.forEach((model) =>
        formData.append("model_names", model)
      );

      const response = await apiFetch(
        "/api/hardware/compare",
        {
          method: "POST",
          body: formData,
        }
      );
      const responseText = await response.text();
      let data: unknown = null;
      if (responseText.trim()) {
        try {
          data = JSON.parse(responseText) as unknown;
        } catch {
          if (response.ok) {
            throw new Error(
              `Máy chủ trả về dữ liệu không hợp lệ (HTTP ${response.status}).`
            );
          }
        }
      }

      if (!response.ok) {
        const detail =
          typeof data === "object" &&
          data !== null &&
          "detail" in data &&
          typeof data.detail === "string"
            ? data.detail
            : responseText.trim().slice(0, 300);
        throw new Error(
          `Yêu cầu so sánh thất bại (HTTP ${response.status})${
            detail ? `: ${detail}` : "."
          }`
        );
      }

      if (!isHardwareComparison(data)) {
        throw new Error(
          `Máy chủ trả về kết quả so sánh không hợp lệ (HTTP ${response.status}).`
        );
      }

      setComparison(data);
    } catch (error) {
      console.error(error);
      setComparisonError(
        error instanceof Error
          ? error.message
          : "Đã xảy ra lỗi khi so sánh model."
      );
    } finally {
      setComparisonLoading(false);
    }
  };

  const handleExportReport = async (
    format: "pdf" | "xlsx"
  ) => {
    if (!result || exportingFormat !== null) {
      return;
    }

    setExportingFormat(format);
    setExportError("");

    try {
      if (!selectedExportSections.length) {
        throw new Error("Chọn ít nhất một mục để đưa vào báo cáo.");
      }

      let directExportEnabled = false;
      let settingsResponse: Response | null = null;
      try {
        settingsResponse = await apiFetch(
          `${API_BASE_URL}/api/reports/export-settings`,
          { cache: "no-store" }
        );
      } catch (error) {
        console.warn(
          "Could not read report export settings; using the governed report flow.",
          error
        );
      }

      if (settingsResponse?.status === 401 || settingsResponse?.status === 403) {
        throw new Error("Bạn cần đăng nhập để xuất báo cáo.");
      }
      if (settingsResponse?.ok) {
        try {
          const exportSettings = await settingsResponse.json();
          directExportEnabled =
            exportSettings.direct_export_enabled === true;
          setDirectExportEnabled(directExportEnabled);
        } catch (error) {
          console.warn(
            "Could not parse report export settings; using the governed report flow.",
            error
          );
        }
      } else if (settingsResponse) {
        console.warn(
          `Could not read report export settings (HTTP ${settingsResponse.status}); using the governed report flow.`
        );
      }

      if (directExportEnabled) {
        const selectedOrganization = exportOrganizations.find(
          (organization) =>
            String(organization.id) === exportOrganizationId
        );
        const selectedPlant = accessiblePlants.find(
          (plant) => String(plant.id) === exportPlantId
        );
        const selectedFactory = selectedPlant
          ? exportFactories.find(
              (factory) => factory.id === selectedPlant.factory_id
            )
          : undefined;
        if (
          !selectedOrganization ||
          !selectedPlant ||
          !selectedFactory ||
          selectedFactory.organization_id !== selectedOrganization.id
        ) {
          throw new Error(
            "Chọn Organization và Plant hợp lệ trước khi xuất trực tiếp."
          );
        }

        const response = await apiFetch(
          `${API_BASE_URL}/api/hardware/export`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              format,
              sections: selectedExportSections,
              organization_id: selectedOrganization.id,
              plant_id: selectedPlant.id,
              payload: result,
            }),
          }
        );
        if (!response.ok) {
          const errorBody = await response.json().catch(() => ({}));
          throw new Error(
            errorBody.detail ?? "Không thể xuất báo cáo trực tiếp."
          );
        }
        const url = URL.createObjectURL(await response.blob());
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = `hardware-analysis.${format}`;
        anchor.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        return;
      }

      window.localStorage.setItem(
        "pending-governed-report",
        JSON.stringify({
          ...result,
          export_sections: selectedExportSections,
        })
      );
      router.push("/reports?create=1");
    } catch (error) {
      console.error("HardwareAI report export failed:", error);
      setExportError(
        error instanceof Error
          ? error.message
          : "Đã xảy ra lỗi khi xuất báo cáo."
      );
    } finally {
      setExportingFormat(null);
    }
  };

  // --------------------------------
  // Clear
  // --------------------------------

  const handleClear = () => {
    setSelectedFile(null);
    setCustomPrompt("");
    setResult(null);
    setExportError("");
    setComparison(null);
    setSelectedModels([]);
    setManualComparisonModels("");
    setError("");
    setComparisonError("");

  };

  // --------------------------------
  // KPI helpers
  // --------------------------------

  const getKPIByNames = (
    names: string[]
  ) => {
    if (!result) {
      return undefined;
    }

    return result.kpis.find(
      (kpi) =>
        names.includes(kpi.name)
    );
  };

  const totalProduction =
    getKPIByNames([
      "Tổng sản lượng",
    ]);

  const defectRate =
    getKPIByNames([
      "Tỷ lệ lỗi chung",
      "Tỷ lệ lỗi tổng thể",
      "Tỷ lệ lỗi",
    ]);

  const totalDowntime =
    getKPIByNames([
      "Tổng downtime",
      "Tổng thời gian dừng máy",
      "Tổng thời gian ngừng máy",
    ]);

  const productCount =
    getKPIByNames([
      "Số lượng sản phẩm",
      "Số sản phẩm",
    ]);

  // --------------------------------
  // Chart
  // --------------------------------

  const maxDailyProduction =
    useMemo(() => {
      if (
        !result ||
        result.daily_production.length === 0
      ) {
        return 0;
      }

      return Math.max(
        ...result.daily_production.map(
          (item) =>
            item.production
        )
      );
    }, [result]);

  const comparisonModels = result
    ? Array.from(
        new Set(
          result.model_performance
            .map((item) => item.model)
            .filter(
              (model): model is string =>
                Boolean(model && model !== "Không xác định")
            )
        )
      )
    : [];

  const isHardwareAnalysis = Boolean(
    result?.analysis_type === "hardware" ||
      result?.analysis_type?.startsWith("hardware_")
  );
  const hardwareModelColumns = isHardwareAnalysis
    ? result?.hardware_profile?.raw_columns.filter((column) =>
        column.toLowerCase().includes("model")
      ) ?? []
    : [];
  const productionComparison =
    comparison?.analysis_type === "hardware_inventory_comparison"
      ? null
      : comparison;

  const comparisonMetrics: Array<{
    key: string;
    label: string;
    unit: string;
    differenceKey: keyof ProductionHardwareComparison["differences"];
    getValue: (model: ComparedModel) => number | null;
  }> = productionComparison
    ? [
        {
          key: "production",
          label: "Production",
          unit: "sản phẩm",
          differenceKey: "production",
          getValue: (model: ComparedModel) => model.production,
        },
        {
          key: "defects",
          label: "Defects",
          unit: "lỗi",
          differenceKey: "defects",
          getValue: (model: ComparedModel) => model.defects,
        },
        {
          key: "defect_rate",
          label: "Defect Rate",
          unit: "%",
          differenceKey: "defect_rate_percentage_points",
          getValue: (model: ComparedModel) => model.defect_rate,
        },
        {
          key: "downtime",
          label: "Downtime",
          unit: "phút",
          differenceKey: "downtime",
          getValue: (model: ComparedModel) => model.downtime,
        },
      ]
    : [];

  const comparisonByModel = useMemo(
      () =>
        new Map(
          (productionComparison?.comparisons ?? []).map((item) => [
            item.model_b,
            item,
          ])
        ),
      [productionComparison]
  );
  const comparisonPageSize = 50;
  const comparisonPageCount = productionComparison
      ? Math.ceil(productionComparison.model_results.length / comparisonPageSize)
      : 0;
  const comparisonPageModels = productionComparison
      ? productionComparison.model_results.slice(
          comparisonPage * comparisonPageSize,
          (comparisonPage + 1) * comparisonPageSize
        )
      : [];

  const formatComparisonValue = (
    value: number | null,
    unit: string
  ) => {
    if (value === null) {
      return "Không đủ dữ liệu";
    }

    const formatted = value.toLocaleString("vi-VN", {
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    });
    return `${formatted} ${unit}`;
  };

  function guardProtectedClick(event: MouseEvent<HTMLElement>) {
    if (hasAuthToken()) {
      return;
    }

    const target = event.target;
    if (!(target instanceof Element)) {
      return;
    }

    const interactive = target.closest(
      "a, button, input, select, textarea, summary, [role='button']",
    );
    if (
      !interactive ||
      interactive.matches('a[href^="#"]') ||
      interactive.closest(".prompt-section, .faq-section") ||
      interactive.closest(".upload-card:not(.multi-upload-card)")
    ) {
      return;
    }

    event.preventDefault();
    event.stopPropagation();
    redirectToLogin();
  }

  function applyPromptTemplate(prompt: string) {
    setCustomPrompt(prompt);
    document.getElementById("file-analysis")?.scrollIntoView({
      behavior: "smooth",
      block: "center",
    });
  }

  function guardProtectedSubmit(event: FormEvent<HTMLElement>) {
    if (hasAuthToken()) {
      return;
    }

    const target = event.target;
    if (
      !(target instanceof Element) ||
      target.closest(".upload-card:not(.multi-upload-card)")
    ) {
      return;
    }

    event.preventDefault();
    event.stopPropagation();
    redirectToLogin();
  }

  return (
    <main
      className="dashboard-app"
      onClickCapture={guardProtectedClick}
      onSubmitCapture={guardProtectedSubmit}
    >

      <div className="background-glow background-glow-one" />
      <div className="background-glow background-glow-two" />

      <div className="dashboard-container">

        {/* -------------------------------- */}
        {/* Hero */}
        {/* -------------------------------- */}

        <section className="dashboard-hero">

          <div className="hero-badge">
            AI Hardware Analytics
          </div>

          <h2>
            Biến dữ liệu sản xuất
            <br />
            thành <span>quyết định rõ ràng.</span>
          </h2>

          <p>
            Tải lên dữ liệu CSV, Excel, PDF hoặc Word để xem KPI, chất lượng,
            xu hướng và các điểm cần ưu tiên trong quy trình sản xuất.
          </p>

          <div className="hero-actions">
            <a className="hero-primary-action" href="#file-analysis">
              Bắt đầu phân tích <span aria-hidden="true">→</span>
            </a>
            <a
              className="hero-secondary-action"
              href="#available-tools"
            >
              Khám phá công cụ
            </a>
          </div>

          <div className="hero-proof-row">
            <span><strong>4</strong> định dạng dữ liệu</span>
            <span><strong>22</strong> góc nhìn chuyên sâu</span>
            <span><strong>Python</strong> tính KPI minh bạch</span>
          </div>

        </section>



        {/* -------------------------------- */}
        {/* Upload */}
        {/* -------------------------------- */}

        <section className="upload-card" id="file-analysis">

          <div className="section-heading">

            <div>

              <span className="section-number">
                01
              </span>

              <div>

                <h3>
                  Hardware data
                </h3>

                <p>
                  Upload dữ liệu phần cứng
                  để bắt đầu phân tích.
                </p>

              </div>

            </div>

            {selectedFile && (
              <button
                type="button"
                className="clear-button"
                onClick={handleClear}
                disabled={loading || comparisonLoading}
              >
                Clear
              </button>
            )}

          </div>



          <form
            onSubmit={handleSubmit}
          >

            <FileDropzone
              accept={SUPPORTED_HARDWARE_FILE_EXTENSIONS.join(",")}
              title="Upload hardware data"
              hint="CSV/XLSX/JSON/XML/PDF/DOCX/TXT/LOG/HTML/ảnh/Parquet/Prometheus · Max 10MB"
              className="file-dropzone-home"
              showSelectedFiles={false}
              disabled={loading || comparisonLoading}
              onFilesSelected={(selected) => handleFileChange(selected[0])}
            >
              <div className="upload-plus">+</div>
              <div>
                <strong>Upload hardware data</strong>
                <span>
                  CSV/XLSX/JSON/XML/PDF/DOCX/TXT/LOG/HTML/ảnh/Parquet/Prometheus · Max
                  10MB · Kéo thả hoặc nhấn để chọn
                </span>
              </div>
            </FileDropzone>



            {selectedFile && (
              <div className="selected-production-file">

                <div>

                  <strong>
                    {selectedFile.name}
                  </strong>

                  <span>
                    {(
                      selectedFile.size /
                      1024
                    ).toFixed(1)} KB
                  </span>

                </div>

                <button
                  type="button"
                  onClick={
                    handleClear
                  }
                  disabled={loading || comparisonLoading}
                >
                  Remove
                </button>

              </div>
            )}

            <label className="custom-prompt-field">
              <span>Prompt riêng (không bắt buộc)</span>
              <input
                type="text"
                value={customPrompt}
                onChange={(event) => setCustomPrompt(event.target.value)}
                placeholder="Ví dụ: Tóm tắt các điểm cần ưu tiên cải thiện"
                maxLength={2000}
                disabled={loading || comparisonLoading}
              />
              <small>
                Để trống prompt, inventory phần cứng vẫn được Gemini phân
                tích mặc định. Nếu Gemini tạm lỗi (ví dụ HTTP 503), kết quả
                phân tích xác định vẫn được giữ.
              </small>
            </label>

            {accessiblePlants.length > 0 && (
              <label className="custom-prompt-field">
                <span>Nhà máy cho lịch sử và báo cáo (không bắt buộc)</span>
                <select
                  value={selectedPlantId}
                  onChange={(event) =>
                    setSelectedPlantId(event.target.value)
                  }
                  disabled={loading || comparisonLoading}
                >
                  <option value="">Không gắn nhà máy</option>
                  {accessiblePlants.map((plant) => (
                    <option key={plant.id} value={plant.id}>
                      {plant.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {plantLoadError && (
              <p className="error-box" role="status">
                {plantLoadError}
              </p>
            )}



            {error && (
              <div className="error-box">

                <strong>
                  Error
                </strong>

                <span>
                  {error}
                </span>

              </div>
            )}

            {loading && (
              <div className="analysis-job-progress" aria-live="polite">
                <div className="analysis-job-progress-heading">
                  <strong>
                    {JOB_STAGE_LABELS[analysisStage] ?? "Đang xử lý"}
                  </strong>
                  <span>{analysisProgress ?? 0}%</span>
                </div>
                <progress
                  max={100}
                  value={analysisProgress ?? 0}
                  aria-label="Tiến trình phân tích"
                />
                {analysisJobId && (
                  <small>Mã tác vụ: {analysisJobId}</small>
                )}
              </div>
            )}


            <div className="upload-footer">

              <div className="upload-hint">

                <span>
                  AI
                </span>

                KPI · Quality · Components · Suppliers · Insights

              </div>

              <button
                type="submit"
                className="analyze-button"
                disabled={loading || comparisonLoading}
              >

                {loading ? (
                  <>
                    <span className="spinner" />

                    Analyzing...
                  </>
                ) : (
                  <>
                    Analyze hardware

                    <span>
                      →
                    </span>
                  </>
                )}

              </button>

            </div>

          </form>

        </section>

        <section className="home-tools-section" id="available-tools">
        <section
          className="content-section available-tools-section"
        >
          <div className="content-section-heading">
            <span className="content-eyebrow">CÔNG CỤ HARDWAREAI</span>
            <h2>Một quy trình. Nhiều góc nhìn vận hành.</h2>
            <p>
              Từ dữ liệu gốc đến so sánh và báo cáo, các công cụ hiện có kết
              nối trong cùng một luồng phân tích.
            </p>
          </div>
          <div className="capability-grid">
            <a className="capability-card capability-card-primary" href="#file-analysis">
              <span className="capability-icon">01</span>
              <span className="capability-status">SẴN SÀNG</span>
              <h3>Phân tích tệp sản xuất</h3>
              <p>
                Tính sản lượng, lỗi, downtime, chất lượng dữ liệu và tạo nhận
                định theo nội dung của bạn.
              </p>
              <span className="capability-link">Tải tệp lên <span aria-hidden="true">↗</span></span>
            </a>
            <a className="capability-card" href="#multi-file-analysis">
              <span className="capability-icon">02</span>
              <span className="capability-status">SẴN SÀNG</span>
              <h3>Phân tích nhiều tệp</h3>
              <p>
                Kiểm tra schema từng file, hợp nhất dữ liệu tương thích hoặc
                tổng hợp kết quả riêng theo miền.
              </p>
              <span className="capability-link">Mở công cụ <span aria-hidden="true">↗</span></span>
            </a>
            <a className="capability-card" href="#file-analysis">
              <span className="capability-icon">03</span>
              <span className="capability-status">SẴN SÀNG</span>
              <h3>So sánh model</h3>
              <p>
                Đối chiếu sản lượng, tỷ lệ lỗi và thời gian dừng giữa các model
                trong cùng bộ dữ liệu.
              </p>
              <span className="capability-link">Tải dữ liệu trước <span aria-hidden="true">↗</span></span>
            </a>
            <Link className="capability-card" href="/history">
              <span className="capability-icon">04</span>
              <span
                className={`capability-status ${protectedToolsStatusClass}`}
              >
                {protectedToolsStatus}
              </span>
              <h3>Lịch sử phân tích</h3>
              <p>
                Mở lại kết quả đã lưu, xem chi tiết và quản lý các lần phân
                tích trước.
              </p>
              <span className="capability-link">Mở lịch sử <span aria-hidden="true">↗</span></span>
            </Link>
            <Link className="capability-card" href="/reports">
              <span className="capability-icon">05</span>
              <span
                className={`capability-status ${protectedToolsStatusClass}`}
              >
                {protectedToolsStatus}
              </span>
              <h3>Báo cáo có kiểm soát</h3>
              <p>
                Soạn bản nháp từ kết quả, quản lý phiên bản và luồng duyệt báo
                cáo.
              </p>
              <span className="capability-link">Mở báo cáo <span aria-hidden="true">↗</span></span>
            </Link>
            <Link className="capability-card" href="/monitoring">
              <span className="capability-icon">06</span>
              <span
                className={`capability-status ${protectedToolsStatusClass}`}
              >
                {protectedToolsStatus}
              </span>
              <h3>Giám sát &amp; cảnh báo</h3>
              <p>
                Theo dõi chỉ số, thiết lập ngưỡng và quản lý cảnh báo cho nhà
                máy.
              </p>
              <span className="capability-link">Mở giám sát <span aria-hidden="true">↗</span></span>
            </Link>
          </div>
        </section>

        <section className="upload-card multi-upload-card" id="multi-file-analysis">
          <div className="section-heading">
            <div>
              <span className="section-number">06</span>
              <div>
                <h3>Phân tích nhiều file</h3>
                <p>
                  Nhận diện schema từng file, phân tích theo đúng miền dữ liệu
                  và không ép các cấu trúc khác nhau vào cùng một bảng.
                </p>
              </div>
            </div>
            {multipleFiles.length > 0 && (
              <button
                type="button"
                className="clear-button"
                onClick={handleClearMultiple}
                disabled={multipleLoading || trendLoading}
              >
                Xóa lựa chọn
              </button>
            )}
          </div>

          <FileDropzone
            accept=".csv,.xlsx"
            title="Chọn các file dữ liệu"
            hint="CSV hoặc XLSX · 2–10 file · Tối đa 10MB mỗi file"
            multiple
            className="file-dropzone-home"
            showSelectedFiles={false}
            disabled={multipleLoading || trendLoading}
            onFilesSelected={handleMultipleFilesChange}
          >
            <div className="upload-plus">+</div>
            <div>
              <strong>Chọn các file dữ liệu</strong>
              <span>
                CSV hoặc XLSX · 2–10 file · Tối đa 10MB mỗi file · Kéo thả hoặc
                nhấn để chọn
              </span>
            </div>
          </FileDropzone>

          {multipleFiles.length > 0 && (
            <div className="multi-selected-files">
              {multipleFiles.map((file) => (
                <div className="multi-selected-file" key={`${file.name}-${file.lastModified}`}>
                  <strong>{file.name}</strong>
                  <span>{(file.size / 1024).toFixed(1)} KB</span>
                </div>
              ))}
            </div>
          )}

          {multipleError && (
            <div className="error-box" role="alert">
              <strong>Lỗi</strong>
              <span>{multipleError}</span>
            </div>
          )}

          <div className="upload-footer multi-upload-footer">
            <div className="upload-hint">
              <span>6.1–6.5</span>
              Nhận diện schema · Phân tích theo miền · Giữ nguồn gốc
            </div>
            <button
              type="button"
              className="analyze-button"
              onClick={handleAnalyzeMultiple}
              disabled={
                multipleLoading ||
                trendLoading ||
                multipleFiles.length < 2 ||
                multipleFiles.length > 10
              }
            >
              {multipleLoading ? (
                <>
                  <span className="spinner" />
                  Đang phân tích...
                </>
              ) : (
                <>
                  Phân tích nhiều file <span>→</span>
                </>
              )}
            </button>
          </div>
        </section>

        {multipleResult && !multipleLoading && (
          multipleResult.analysis_type === "hardware_multi_file" ? (
            <section
              id="multi-file-dashboard"
              className="production-dashboard multi-file-dashboard"
            >
              <div className="dashboard-heading">
                <div>
                  <div className="result-label">HARDWARE MULTI-FILE</div>
                  <h2>Kết quả phân tích nhiều file phần cứng</h2>
                  <p>{multipleResult.merge_note}</p>
                </div>
                <div className="data-file">
                  <span>TRẠNG THÁI</span>
                  <strong>
                    {multipleResult.status === "completed_with_warnings"
                      ? "Hoàn tất, có cảnh báo"
                      : multipleResult.status === "failed"
                        ? "Không thể phân tích"
                        : "Hoàn tất"}
                  </strong>
                </div>
              </div>

              <div className="multi-file-stat-grid">
                <div className="multi-file-stat">
                  <span>File đã phân tích</span>
                  <strong>
                    {multipleResult.files_analyzed}/
                    {multipleResult.files_processed}
                  </strong>
                </div>
                <div className="multi-file-stat">
                  <span>Bản ghi phần cứng</span>
                  <strong>
                    {multipleResult.hardware_records_analyzed.toLocaleString(
                      "vi-VN"
                    )}
                  </strong>
                </div>
                <div className="multi-file-stat">
                  <span>Ca kiểm thử đã chạy</span>
                  <strong>
                    {multipleResult.test_cases_executed.toLocaleString(
                      "vi-VN"
                    )}
                  </strong>
                </div>
                <div className="multi-file-stat">
                  <span>File lỗi / không tương thích</span>
                  <strong>
                    {(
                      multipleResult.files_failed +
                      multipleResult.files_incompatible
                    ).toLocaleString("vi-VN")}
                  </strong>
                </div>
              </div>

              <section className="dashboard-card multi-file-reports">
                <div className="dashboard-card-header">
                  <div>
                    <span>01</span>
                    <h3>Kết quả theo file</h3>
                  </div>
                  <p>{multipleResult.summary}</p>
                </div>
                <div className="file-report-list">
                  {multipleResult.file_analyses.map((file, fileIndex) => (
                    <article
                      className="file-report"
                      key={`${file.filename}-${file.status}-${fileIndex}`}
                    >
                      <div className="file-report-heading">
                        <div>
                          <strong>{file.filename}</strong>
                          {file.analysis_type && (
                            <span>
                              {file.analysis_type ===
                              "hardware_standards_test_suite"
                                ? "Bộ ca kiểm thử tiêu chuẩn"
                                : "Phân tích dữ liệu phần cứng"}
                            </span>
                          )}
                        </div>
                        <span
                          className={`file-status file-status-${file.status}`}
                        >
                          {file.status === "analyzed"
                            ? "Đã phân tích"
                            : file.status === "incompatible"
                              ? "Không tương thích"
                              : "Lỗi"}
                        </span>
                      </div>
                      {file.summary && <p>{file.summary}</p>}
                      {file.metrics?.hardware_records ? (
                        <p>
                          {file.metrics.hardware_records.toLocaleString(
                            "vi-VN"
                          )}{" "}
                          bản ghi phần cứng
                        </p>
                      ) : null}
                      {file.metrics?.test_cases_executed ? (
                        <div className="file-report-kpi-counts">
                          <span>
                            <strong>Ca đã chạy:</strong>{" "}
                            {file.metrics.test_cases_executed}
                          </span>
                          {typeof file.metrics.test_cases_correct ===
                            "number" &&
                            typeof file.metrics.test_cases_evaluated ===
                              "number" && (
                              <span>
                                <strong>Đối chiếu kỳ vọng:</strong>{" "}
                                {file.metrics.test_cases_correct}/
                                {file.metrics.test_cases_evaluated}
                              </span>
                            )}
                          {typeof file.metrics.test_suite_score_percentage ===
                            "number" && (
                            <span>
                              <strong>Điểm bộ test:</strong>{" "}
                              {file.metrics.test_suite_score_percentage}%
                            </span>
                          )}
                        </div>
                      ) : null}
                      {(file.metrics?.detected_standards?.length ?? 0) > 0 && (
                        <p>
                          <strong>Tiêu chuẩn phát hiện:</strong>{" "}
                          {file.metrics?.detected_standards?.join(", ")}
                        </p>
                      )}
                      {file.error && (
                        <div className="file-report-issues">
                          <span>{file.error}</span>
                        </div>
                      )}
                      {(file.warnings?.length ?? 0) > 0 && (
                        <ul className="file-report-warnings">
                          {file.warnings?.map((warning) => (
                            <li key={warning}>{warning}</li>
                          ))}
                        </ul>
                      )}
                    </article>
                  ))}
                </div>
              </section>
            </section>
          ) : (
          <section
            id="multi-file-dashboard"
            className="production-dashboard multi-file-dashboard"
          >
            <div className="dashboard-heading">
              <div>
                <div className="result-label">MULTI-FILE DATASET</div>
                <h2>Kiểm tra dữ liệu đã gộp</h2>
                <p>
                  File có cảnh báo vẫn được gộp; bản ghi lỗi được giữ lại và
                  báo cáo, còn bản ghi trùng chỉ được cảnh báo, không tự xóa.
                </p>
              </div>
              <div className="data-file">
                <span>TRẠNG THÁI</span>
                <strong>
                  {multipleResult.status === "completed_with_warnings"
                    ? "Hoàn tất, có cảnh báo"
                    : multipleResult.status === "failed"
                      ? "Không thể gộp"
                      : "Hoàn tất"}
                </strong>
              </div>
            </div>

            <div className="multi-file-stat-grid">
              <div className="multi-file-stat">
                <span>File đã nhận</span>
                <strong>{multipleResult.files_processed}</strong>
              </div>
              <div className="multi-file-stat">
                <span>File đã gộp</span>
                <strong>{multipleResult.files_merged}</strong>
              </div>
              <div className="multi-file-stat">
                <span>Dòng sau khi gộp</span>
                <strong>
                  {multipleResult.rows_merged.toLocaleString("vi-VN")}
                </strong>
              </div>
              <div className="multi-file-stat">
                <span>Dòng trùng phát hiện</span>
                <strong>{multipleResult.duplicate_rows_detected}</strong>
              </div>
            </div>

            <section
              className="dashboard-card multi-file-quality"
              aria-label="Thống kê chất lượng dữ liệu"
            >
              <div className="dashboard-card-header">
                <div>
                  <span>01</span>
                  <h3>Thống kê sử dụng cho KPI</h3>
                </div>
                <p>
                  Số dòng theo từng chỉ tiêu có thể khác nhau và có thể chồng
                  lấp giữa các nhóm loại trừ.
                </p>
              </div>
              <div className="multi-file-quality-grid">
                {[
                  ["production", "Sản lượng"],
                  ["defects", "Số lỗi"],
                  ["defect_rate", "Tỷ lệ lỗi"],
                  ["downtime", "Downtime"],
                ].map(([metric, label]) => (
                  <div className="multi-file-quality-metric" key={metric}>
                    <strong>{label}</strong>
                    <span>
                      {multipleResult.rows_valid_for_kpi[
                        metric as keyof typeof multipleResult.rows_valid_for_kpi
                      ].toLocaleString("vi-VN")}{" "}
                      dòng dùng
                    </span>
                    <span>
                      {multipleResult.rows_excluded_from_analysis[
                        metric as keyof typeof multipleResult.rows_valid_for_kpi
                      ].toLocaleString("vi-VN")}{" "}
                      dòng loại trừ
                    </span>
                  </div>
                ))}
              </div>
              <p className="multi-file-quality-warning">
                {multipleResult.rows_with_warnings.toLocaleString("vi-VN")}{" "}
                dòng có ít nhất một cảnh báo; các bản ghi trùng vẫn được giữ
                trong dataset.
              </p>
              <p className="multi-file-quality-warning">
                {
                  multipleResult.rows_excluded_from_analysis.time_series
                }{" "}
                dòng không xếp được vào chuỗi thời gian do thiếu hoặc sai ngày.
              </p>
            </section>

            <section className="dashboard-card multi-file-reports">
              <div className="dashboard-card-header">
                <div>
                  <span>01</span>
                  <h3>Báo cáo theo file</h3>
                </div>
                <p>
                  {multipleResult.files_skipped} file bỏ qua ·{" "}
                  {multipleResult.rows_skipped} dòng không gộp
                </p>
              </div>
              <div className="file-report-list">
                {multipleResult.file_reports.map((file, fileIndex) => (
                  <article
                    className="file-report"
                    key={`${file.filename}-${file.status}-${fileIndex}`}
                  >
                    <div className="file-report-heading">
                      <div>
                        <strong>{file.filename}</strong>
                        <span>
                          {file.rows_read.toLocaleString("vi-VN")} dòng đọc
                          {typeof file.rows_merged === "number" &&
                            ` · ${file.rows_merged.toLocaleString("vi-VN")} dòng đã gộp`}
                          {typeof file.rows_skipped === "number" &&
                            file.rows_skipped > 0 &&
                            ` · ${file.rows_skipped.toLocaleString("vi-VN")} dòng bỏ qua`}
                          {typeof file.rows_with_warnings === "number" &&
                            ` · ${file.rows_with_warnings.toLocaleString("vi-VN")} dòng có cảnh báo`}
                        </span>
                      </div>
                      <span
                        className={`file-status file-status-${file.status}`}
                      >
                        {file.status === "merged"
                          ? "Đã gộp"
                          : file.status === "merged_with_warnings"
                            ? "Gộp có cảnh báo"
                            : file.status === "skipped"
                              ? "Đã bỏ qua"
                              : file.status}
                      </span>
                    </div>
                    {file.rows_valid_for_kpi &&
                      file.rows_excluded_from_analysis && (
                        <div className="file-report-kpi-counts">
                          {[
                            ["production", "Sản lượng"],
                            ["defects", "Số lỗi"],
                            ["defect_rate", "Tỷ lệ lỗi"],
                            ["downtime", "Downtime"],
                          ].map(([metric, label]) => (
                            <span key={metric}>
                              <strong>{label}:</strong>{" "}
                              {file.rows_valid_for_kpi?.[
                                metric as keyof typeof file.rows_valid_for_kpi
                              ].toLocaleString("vi-VN")}{" "}
                              dùng ·{" "}
                              {file.rows_excluded_from_analysis?.[
                                metric as keyof typeof file.rows_valid_for_kpi
                              ].toLocaleString("vi-VN")}{" "}
                              loại trừ
                            </span>
                          ))}
                          <span>
                            <strong>Chuỗi thời gian:</strong>{" "}
                            {file.rows_excluded_from_analysis.time_series.toLocaleString(
                              "vi-VN"
                            )}{" "}
                            dòng không xếp theo ngày
                          </span>
                        </div>
                      )}
                    {(file.invalid_dates > 0 ||
                      file.invalid_numeric_values > 0 ||
                      file.negative_values > 0 ||
                      file.missing_required_columns.length > 0 ||
                      file.error) && (
                      <div className="file-report-issues">
                        {file.invalid_dates > 0 && (
                          <span>{file.invalid_dates} ngày không hợp lệ</span>
                        )}
                        {file.invalid_numeric_values > 0 && (
                          <span>
                            {file.invalid_numeric_values} giá trị số sai định dạng
                          </span>
                        )}
                        {file.negative_values > 0 && (
                          <span>{file.negative_values} giá trị âm</span>
                        )}
                        {file.missing_required_columns.length > 0 && (
                          <span>
                            Thiếu cột: {file.missing_required_columns.join(", ")}
                          </span>
                        )}
                        {file.error && <span>{file.error}</span>}
                      </div>
                    )}
                    {(file.warnings?.length ?? 0) > 0 && (
                      <ul className="file-report-warnings">
                        {file.warnings?.map((warning) => (
                          <li key={warning}>{warning}</li>
                        ))}
                      </ul>
                    )}
                  </article>
                ))}
              </div>
            </section>

            {!multipleResult.dataset_id ? (
              <div className="trend-empty-state" role="status">
                Không có file hợp lệ để tạo dataset. Hãy kiểm tra báo cáo file,
                rồi tải lên các file có cột bắt buộc hợp lệ.
              </div>
            ) : (
              <section className="dashboard-card trend-controls-card">
                <div className="dashboard-card-header">
                  <div>
                    <span>02</span>
                    <h3>Phân tích xu hướng</h3>
                  </div>
                  <p>
                    Dataset lưu tạm trong backend
                    {multipleResult.dataset_cache_ttl_seconds
                      ? ` · hết hạn sau ${Math.round(
                          multipleResult.dataset_cache_ttl_seconds / 60
                        )} phút`
                      : ""}
                  </p>
                </div>
                <div className="trend-controls">
                  <label>
                    <span>Gộp theo</span>
                    <select
                      value={trendGranularity}
                      onChange={(event) => {
                        setTrendGranularity(
                          event.target.value as "day" | "week" | "month"
                        );
                        setTrendResult(null);
                      }}
                      disabled={trendLoading}
                    >
                      <option value="day">Ngày</option>
                      <option value="week">Tuần (ISO, từ thứ Hai)</option>
                      <option value="month">Tháng</option>
                    </select>
                  </label>
                  <label>
                    <span>Từ ngày (không bắt buộc)</span>
                    <input
                      type="date"
                      value={trendStartDate}
                      onChange={(event) => {
                        setTrendStartDate(event.target.value);
                        setTrendResult(null);
                      }}
                      disabled={trendLoading}
                    />
                  </label>
                  <label>
                    <span>Đến ngày (không bắt buộc)</span>
                    <input
                      type="date"
                      value={trendEndDate}
                      onChange={(event) => {
                        setTrendEndDate(event.target.value);
                        setTrendResult(null);
                      }}
                      disabled={trendLoading}
                    />
                  </label>
                  <button
                    type="button"
                    className="analyze-button trend-submit"
                    onClick={handleAnalyzeTrends}
                    disabled={trendLoading}
                  >
                    {trendLoading ? (
                      <>
                        <span className="spinner" />
                        Đang phân tích...
                      </>
                    ) : (
                      <>Phân tích xu hướng <span>→</span></>
                    )}
                  </button>
                </div>
                {trendError && (
                  <div className="error-box" role="alert">
                    <strong>Lỗi</strong>
                    <span>{trendError}</span>
                  </div>
                )}
              </section>
            )}

            {trendResult && <HardwareTrendDashboard result={trendResult} />}

            {multipleResult.dataset_id && (
              <section className="dashboard-card intervention-controls-card">
                <div className="dashboard-card-header">
                  <div>
                    <span>03</span>
                    <h3>So sánh trước và sau can thiệp</h3>
                  </div>
                  <p>
                    KPI và kết luận được tính bằng Python. Gemini chỉ hỗ trợ
                    diễn giải; kết quả sẽ được lưu trong lịch sử phân tích.
                  </p>
                </div>

                <div className="intervention-controls">
                  <label>
                    <span>Từ ngày trước can thiệp</span>
                    <input
                      type="date"
                      value={interventionBeforeStart}
                      onChange={(event) => {
                        setInterventionBeforeStart(event.target.value);
                        setInterventionResult(null);
                      }}
                      disabled={interventionLoading}
                      required
                    />
                  </label>
                  <label>
                    <span>Đến ngày trước can thiệp</span>
                    <input
                      type="date"
                      value={interventionBeforeEnd}
                      onChange={(event) => {
                        setInterventionBeforeEnd(event.target.value);
                        setInterventionResult(null);
                      }}
                      disabled={interventionLoading}
                      required
                    />
                  </label>
                  <label>
                    <span>Từ ngày sau can thiệp</span>
                    <input
                      type="date"
                      value={interventionAfterStart}
                      onChange={(event) => {
                        setInterventionAfterStart(event.target.value);
                        setInterventionResult(null);
                      }}
                      disabled={interventionLoading}
                      required
                    />
                  </label>
                  <label>
                    <span>Đến ngày sau can thiệp</span>
                    <input
                      type="date"
                      value={interventionAfterEnd}
                      onChange={(event) => {
                        setInterventionAfterEnd(event.target.value);
                        setInterventionResult(null);
                      }}
                      disabled={interventionLoading}
                      required
                    />
                  </label>
                  <label className="intervention-model-field">
                    <span>Model (không bắt buộc)</span>
                    <input
                      type="text"
                      value={interventionModel}
                      onChange={(event) => {
                        setInterventionModel(event.target.value);
                        setInterventionResult(null);
                      }}
                      placeholder="Ví dụ: MB-PRO-X1"
                      disabled={interventionLoading}
                    />
                  </label>
                  <button
                    type="button"
                    className="analyze-button trend-submit"
                    onClick={handleEvaluateIntervention}
                    disabled={interventionLoading}
                  >
                    {interventionLoading ? (
                      <>
                        <span className="spinner" />
                        Đang đánh giá...
                      </>
                    ) : (
                      <>Đánh giá can thiệp <span>→</span></>
                    )}
                  </button>
                </div>

                <p className="intervention-form-note">
                  Hai khoảng ngày không được chồng lấn. Khi độ dài kỳ khác
                  nhau, sản lượng và downtime mỗi ngày sẽ được dùng để so sánh
                  tác động vận hành; tổng số lỗi vẫn được hiển thị riêng.
                </p>
                {interventionError && (
                  <div className="error-box" role="alert">
                    <strong>Không thể đánh giá</strong>
                    <span>{interventionError}</span>
                  </div>
                )}
              </section>
            )}

            {interventionResult && (
              <div id="hardware-intervention-result">
                <HardwareInterventionDashboard result={interventionResult} />
              </div>
            )}
          </section>
          )
        )}
        </section>

        <section className="home-story-section">
          <div className="home-story-heading">
            <span className="content-eyebrow">HARDWAREAI GIÚP GÌ?</span>
            <h2>Dữ liệu sản xuất rõ ràng hơn, quyết định vững hơn.</h2>
            <p>
              Từ lúc nhận tệp đến khi theo dõi cải tiến, HardwareAI giúp đội
              ngũ làm việc với cùng một bức tranh vận hành.
            </p>
          </div>
          <div className="home-story-list">
            {homeFeatures.map((feature, index) => (
              <article
                className={`home-story-row${index % 2 ? " is-reversed" : ""}`}
                key={feature.kind}
              >
                <div className="home-story-copy">
                  <span className="home-story-category">{feature.category}</span>
                  <h3>{feature.title}</h3>
                  <p>{feature.description}</p>
                </div>
                <HomeFeatureIllustration kind={feature.kind} />
              </article>
            ))}
          </div>
        </section>

        <section className="home-story-section home-use-cases">
          <div className="home-story-heading">
            <span className="content-eyebrow">PHÂN TÍCH CHO NHÀ MÁY</span>
            <h2>Các bài toán vận hành HardwareAI hỗ trợ.</h2>
            <p>
              Chọn góc nhìn theo nhu cầu của đội ngũ; mỗi kết quả cần được đối
              chiếu với dữ liệu nguồn và bối cảnh thực tế.
            </p>
          </div>
          <div className="home-story-list">
            {homeUseCases.map((useCase, index) => (
              <article
                className={`home-story-row${index % 2 ? " is-reversed" : ""}`}
                key={useCase.kind}
              >
                <div className="home-story-copy">
                  <span className="home-story-category">{useCase.category}</span>
                  <h3>{useCase.title}</h3>
                  <p>{useCase.description}</p>
                </div>
                <HomeFeatureIllustration kind={useCase.kind} />
              </article>
            ))}
          </div>
        </section>

        <section className="workflow-section">
          <div className="workflow-copy">
            <span className="content-eyebrow">CÁCH BẮT ĐẦU</span>
            <h2>Từ tệp dữ liệu đến kế hoạch hành động.</h2>
            <p>
              Chọn dữ liệu, kiểm tra chất lượng, xem KPI và xác minh kết quả
              trước khi đưa ra quyết định vận hành.
            </p>
          </div>
          <ol className="workflow-steps">
            <li>
              <span>01</span>
              <div>
                <strong>Tải dữ liệu</strong>
                <p>Chọn CSV, Excel, PDF hoặc DOCX.</p>
              </div>
            </li>
            <li>
              <span>02</span>
              <div>
                <strong>Kiểm tra &amp; phân tích</strong>
                <p>Xem chất lượng dữ liệu, KPI và xu hướng.</p>
              </div>
            </li>
            <li>
              <span>03</span>
              <div>
                <strong>Chia sẻ kết quả</strong>
                <p>Lưu lịch sử hoặc tạo báo cáo cho đội ngũ.</p>
              </div>
            </li>
          </ol>
        </section>

        <section className="prompt-section">
          <div className="content-section-heading">
            <span className="content-eyebrow">GỢI Ý PROMPT</span>
            <h2>Bắt đầu bằng một câu hỏi cụ thể.</h2>
            <p>
              Nêu rõ chỉ số, nhóm cần so sánh và khoảng thời gian để kết quả
              tập trung hơn.
            </p>
          </div>
          <div className="prompt-guidance-grid">
            <article>
              <span>01</span>
              <strong>Chọn câu hỏi</strong>
              <p>Bạn muốn tìm nguyên nhân, so sánh hay theo dõi xu hướng?</p>
            </article>
            <article>
              <span>02</span>
              <strong>Nêu phạm vi</strong>
              <p>Chỉ rõ model, nhà cung cấp hoặc thời gian cần xem.</p>
            </article>
            <article>
              <span>03</span>
              <strong>Yêu cầu bằng chứng</strong>
              <p>Đề nghị số liệu, giả định và các giới hạn dữ liệu.</p>
            </article>
          </div>
          <div className="prompt-template-list">
            {[
              "Phân tích các yếu tố liên quan đến tỷ lệ lỗi theo model và nhà cung cấp; nêu số liệu hỗ trợ từng nhận định.",
              "So sánh sản lượng và downtime theo ngày, chỉ ra những giai đoạn có thay đổi đáng chú ý.",
              "Tóm tắt chất lượng dữ liệu, các giới hạn phân tích và những điểm cần xác minh trước khi ra quyết định.",
            ].map((prompt) => (
              <button
                className="prompt-template"
                key={prompt}
                type="button"
                onClick={() => applyPromptTemplate(prompt)}
              >
                <span>“{prompt}”</span>
                <strong>
                  Dùng gợi ý <span aria-hidden="true">↗</span>
                </strong>
              </button>
            ))}
          </div>
        </section>

        <section className="faq-section">
          <div className="content-section-heading">
            <span className="content-eyebrow">CÂU HỎI THƯỜNG GẶP</span>
            <h2>Trước khi bạn bắt đầu.</h2>
          </div>
          <div className="faq-list">
            <details>
              <summary>HardwareAI nhận những định dạng tệp nào?</summary>
              <p>
                Phân tích một tệp hỗ trợ CSV, XLSX, PDF có bảng văn bản và
                DOCX. Chức năng gộp nhiều tệp hiện hỗ trợ CSV và XLSX.
              </p>
            </details>
            <details>
              <summary>Kết quả có thể lưu lại để xem sau không?</summary>
              <p>
                Có. Đăng nhập để xem lịch sử phân tích, mở lại chi tiết và sử
                dụng các chức năng báo cáo.
              </p>
            </details>
            <details>
              <summary>AI có tự quyết định KPI và cảnh báo không?</summary>
              <p>
                Các KPI và điều kiện cảnh báo được hệ thống tính toán; phần AI
                hỗ trợ diễn giải kết quả và gợi ý nội dung cần kiểm tra.
              </p>
            </details>
            <details>
              <summary>
                Tôi có thể yêu cầu phân tích theo câu hỏi riêng không?
              </summary>
              <p>
                Có. Nhập câu hỏi trong phần phân tích tệp để bổ sung góc nhìn
                theo phạm vi bạn quan tâm.
              </p>
            </details>
          </div>
        </section>

        {/* -------------------------------- */}
        {/* Loading */}
        {/* -------------------------------- */}

        {loading && (
          <section className="dashboard-loading">

            <div className="loading-animation">

              <span />
              <span />
              <span />

            </div>

            <h3>
              HardwareAI is analyzing hardware data
            </h3>

            <p>
              Calculating KPIs and generating
              hardware intelligence...
            </p>

          </section>
        )}



        {/* -------------------------------- */}
        {/* Dashboard */}
        {/* -------------------------------- */}

        {result && !loading && (
          <section
            id="dashboard"
            className="production-dashboard"
          >

            {/* Dashboard heading */}

            <div className="dashboard-heading">

              <div>

                <div className="result-label">
                  KẾT QUẢ PHÂN TÍCH
                </div>

                <h2>
                  <AIText>{result.title}</AIText>
                </h2>

                <p>
                  <AIText>{result.summary}</AIText>
                </p>

                {result.analysis_context && (
                  <div className="analysis-trace">
                    <span>
                      Run {result.analysis_context.run_id.slice(0, 8)} ·{" "}
                      {result.analysis_context.source.format.toUpperCase()} ·{" "}
                      SHA-256{" "}
                      {result.analysis_context.source.sha256.slice(0, 12)}
                    </span>
                    {result.analysis_history_id && (
                      <Link href="/history">
                        Lịch sử #{result.analysis_history_id}
                      </Link>
                    )}
                  </div>
                )}

              </div>

              <div className="data-file">

                <span>
                  TỆP DỮ LIỆU
                </span>

                <strong>
                  {selectedFile?.name}
                </strong>

              </div>

            </div>

            {result.unified_analysis && (
              <section className="dashboard-card" id="unified-analysis">
                <div className="dashboard-card-header">
                  <div>
                    <span>01</span>
                    <h3>Manufacturing Analytics Engine</h3>
                  </div>
                  <p>
                    Schema {result.unified_analysis.schema_version} · AI{" "}
                    {result.unified_analysis.ai_status}
                  </p>
                </div>

                <p>{result.unified_analysis.executive_summary}</p>
                <p>
                  Data quality:{" "}
                  {result.unified_analysis.data_quality.quality_score}%
                  {" · "}
                  {result.unified_analysis.data_quality.rows_used_for_analysis.toLocaleString(
                    "vi-VN"
                  )}{" "}
                  dòng được phân tích ·{" "}
                  {result.unified_analysis.evidence_references.length} evidence
                  {result.unified_analysis.confidence_assessment
                    ? ` · Độ tin cậy ${result.unified_analysis.confidence_assessment.level} (${result.unified_analysis.confidence_assessment.score}/100, không phải xác suất)`
                    : ""}
                </p>
                {result.unified_analysis.analysis_scope && (
                  <>
                    <p>
                      Phạm vi: {result.unified_analysis.analysis_scope.input_records}{" "}
                      dòng đầu vào ·{" "}
                      {result.unified_analysis.analysis_scope.valid_records} hợp lệ ·{" "}
                      {result.unified_analysis.analysis_scope.duplicate_records} trùng ·{" "}
                      {result.unified_analysis.analysis_scope.invalid_records} không hợp lệ ·{" "}
                      {result.unified_analysis.analysis_scope.empty_records} rỗng ·{" "}
                      {result.unified_analysis.analysis_scope.eligible_records} đủ điều kiện ·{" "}
                      {result.unified_analysis.analysis_scope.excluded_records} bị loại.
                    </p>
                    <p>
                      {result.unified_analysis.analysis_scope.eligibility_basis}
                    </p>
                  </>
                )}

                <div className="kpi-grid">
                  {Object.entries(
                    result.unified_analysis.kpi_results
                  ).map(([name, metric]) => {
                    const scope =
                      result.unified_analysis?.metric_scope?.[name];
                    return (
                      <div className="kpi-card" key={name}>
                        <div className="kpi-label">{name}</div>
                        <div className="kpi-value">
                          {metric.value === null
                            ? "—"
                            : metric.value.toLocaleString("vi-VN")}
                        </div>
                        <span className="kpi-unit">
                          {metric.unit} · {scope?.record_count ?? metric.record_count} bản ghi
                        </span>
                        {scope && (
                          <small>
                            {scope.source_available
                              ? `${scope.excluded_records} bản ghi không đủ dữ liệu cho metric`
                              : "Không có trường nguồn cho metric"}
                            {" · "}
                            {scope.basis}
                          </small>
                        )}
                      </div>
                    );
                  })}
                </div>

                {result.unified_analysis.analysis_limitations.length > 0 && (
                  <ul>
                    {result.unified_analysis.analysis_limitations.map(
                      (limitation) => (
                        <li key={limitation}>{limitation}</li>
                      )
                    )}
                  </ul>
                )}

                {result.unified_analysis.detected_anomalies.length > 0 && (
                  <div>
                    <h4>Outlier cần xác minh</h4>
                    <ul>
                      {result.unified_analysis.detected_anomalies.map(
                        (anomaly) => (
                          <li
                            key={`${anomaly.metric}-${anomaly.period}`}
                          >
                            {anomaly.metric} · {anomaly.period}:{" "}
                            {anomaly.observed.toLocaleString("vi-VN")}{" "}
                            {anomaly.unit} ({anomaly.evidence_ids.join(", ")})
                          </li>
                        )
                      )}
                    </ul>
                  </div>
                )}
              </section>
            )}

            {result.hardware_standards &&
              result.hardware_standards.detected_standards.length > 0 && (
                <section className="dashboard-card" id="hardware-standards">
                  <div className="dashboard-card-header">
                    <div>
                      <h3>Chuẩn phần cứng nhận diện</h3>
                    </div>
                  </div>
                  {result.hardware_standards.physical_hardware_focus.length > 0 && (
                    <p>
                      Nhận diện được:{" "}
                      {result.hardware_standards.physical_hardware_focus
                        .map(hardwareLabel)
                        .join(", ")}
                    </p>
                  )}
                  {result.hardware_standards.firmware_focus.length > 0 && (
                    <p>
                      Firmware và cấu hình:{" "}
                      {result.hardware_standards.firmware_focus
                        .map(hardwareLabel)
                        .join(", ")}
                    </p>
                  )}
                  <ul>
                    {result.hardware_standards.detected_standards.map((standard) => (
                      <li key={standard.id}>
                        <strong>{standard.name}</strong>{" "}
                        — {standard.full_name}
                        {" · Nguồn: "}
                        <a
                          href={standard.source.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {standard.source.name.replace(/ Standards?$/i, "")}
                        </a>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

            {result.ingestion && result.hardware_workbook_analysis && (
              <section className="dashboard-card" id="hardware-workbook-analysis">
                <div className="dashboard-card-header">
                  <div>
                    <span>XLSX</span>
                    <h3>Phân tích workbook phần cứng</h3>
                  </div>
                  <p>
                    {result.ingestion.total_sheets} sheet ·{" "}
                    {result.ingestion.sheets_with_data} có dữ liệu ·{" "}
                    {result.ingestion.total_data_rows} dòng tổng ·{" "}
                    {result.ingestion.hardware_data_rows} dòng phần cứng
                  </p>
                </div>
                <p>
                  Phân loại:{" "}
                  {result.hardware_workbook_analysis.analysis_type} · dữ liệu
                  gốc {result.ingestion.source_preserved ? "được giữ nguyên" : "chưa được xác nhận"}
                </p>
                <p>
                  Chất lượng dữ liệu:{" "}
                  {result.data_quality.quality_score === null
                    ? "chưa đánh giá"
                    : `${result.data_quality.quality_score}%`}
                  {" · "}
                  {result.data_quality.valid_rows ?? 0}/
                  {result.data_quality.data_rows} dòng hợp lệ ·{" "}
                  {result.data_quality.invalid_rows ?? 0} không hợp lệ ·{" "}
                  {result.data_quality.duplicate_rows ?? 0} trùng ·{" "}
                  {result.data_quality.empty_rows ?? 0} dòng trống
                </p>
                {result.hardware_workbook_analysis.test_suite && (
                  <div>
                    {(() => {
                      const suite =
                        result.hardware_workbook_analysis.test_suite!;
                      return (
                        <>
                          <h4>
                            HardwareAI Test Suite: {suite.executed_count}/
                            {suite.test_case_count} ca đã chạy ·{" "}
                            {suite.score.earned_points}/{suite.score.max_points} điểm (
                            {suite.score.percentage ?? 0}%)
                          </h4>
                          <p>{suite.note}</p>
                          <p>
                            Expected vs Actual: {suite.accuracy.correct_cases}/
                            {suite.accuracy.evaluated_cases} đúng kỳ vọng
                            {suite.accuracy.percentage !== null
                              ? ` (${suite.accuracy.percentage}%)`
                              : ""}
                            {" · "}
                            PASS {suite.status_counts.PASS ?? 0} · FAIL{" "}
                            {suite.status_counts.FAIL ?? 0} · WARNING{" "}
                            {suite.status_counts.WARNING ?? 0} · UNKNOWN{" "}
                            {suite.status_counts.UNKNOWN ?? 0}
                          </p>
                          <p>
                            Đã nhận diện {suite.detected_standards.length} chuẩn ·{" "}
                            {suite.recognized_fields.length} trường ·{" "}
                            {suite.expected_detection_criteria_rows} dòng expected criteria ·{" "}
                            {suite.relationships.length} liên kết ·{" "}
                            {suite.conflicts.length} xung đột
                          </p>
                          <p>
                            Lỗi: nhận diện{" "}
                            {suite.error_counts.detection_errors ?? 0} · trích xuất{" "}
                            {suite.error_counts.extraction_errors ?? 0} · chuẩn hóa{" "}
                            {suite.error_counts.normalization_errors ?? 0} · expected{" "}
                            {suite.error_counts.inference_errors ?? 0}
                          </p>
                          <div className="table-scroll">
                            <table className="data-table">
                              <thead>
                                <tr>
                                  <th>Nhóm</th>
                                  <th>Điểm</th>
                                  <th>Độ chính xác</th>
                                  <th>Trạng thái</th>
                                </tr>
                              </thead>
                              <tbody>
                                {Object.entries(suite.group_results).map(
                                  ([group, result]) => (
                                    <tr key={group}>
                                      <td>{group}</td>
                                      <td>
                                        {result.score}/{result.max_score}
                                      </td>
                                      <td>
                                        {result.accuracy === null
                                          ? "chưa đánh giá"
                                          : `${(result.accuracy * 100).toFixed(2)}%`}
                                      </td>
                                      <td>
                                        PASS {result.status_counts.PASS ?? 0} ·
                                        FAIL {result.status_counts.FAIL ?? 0} ·
                                        WARNING {result.status_counts.WARNING ?? 0} ·
                                        UNKNOWN {result.status_counts.UNKNOWN ?? 0}
                                      </td>
                                    </tr>
                                  )
                                )}
                              </tbody>
                            </table>
                          </div>
                          <details>
                            <summary>
                              Xem Expected vs Actual theo từng Test_ID
                            </summary>
                            <div className="table-scroll">
                              <table className="data-table">
                                <thead>
                                  <tr>
                                    <th>Test ID</th>
                                    <th>Nhóm / tiêu chuẩn</th>
                                    <th>Raw Input / Expected</th>
                                    <th>Actual / điểm</th>
                                    <th>Tiêu chí chấm</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {suite.cases.map((testCase) => (
                                    <tr
                                      key={`${testCase.source_sheet}-${testCase.test_id}`}
                                    >
                                      <td>{testCase.test_id}</td>
                                      <td>
                                        {testCase.test_area}
                                        {testCase.standard_or_source
                                          ? ` · ${testCase.standard_or_source}`
                                          : ""}
                                      </td>
                                      <td>
                                        <strong>{testCase.input_format}</strong>
                                        <pre>{testCase.raw_input}</pre>
                                        <strong>Expected:</strong>{" "}
                                        {testCase.expected_detection}
                                        {testCase.expected_result
                                          ? ` · ${testCase.expected_result}`
                                          : ""}
                                      </td>
                                      <td>
                                        <strong>
                                          {testCase.evaluation?.status ??
                                            testCase.execution_status}
                                        </strong>
                                        <p>
                                          Actual:{" "}
                                          {testCase.actual?.assessment ?? "UNKNOWN"}
                                        </p>
                                        {" · "}
                                        {testCase.evaluation?.score ?? 0}/
                                        {testCase.evaluation?.max_score ?? 5}
                                        <p>
                                          Chuẩn:{" "}
                                          {testCase.actual?.detected_standards
                                            .map((standard) => standard.id)
                                            .join(", ") || "—"}
                                        </p>
                                        <p>
                                          Trường:{" "}
                                          {testCase.actual?.recognized_fields
                                            .join(", ") || "—"}
                                        </p>
                                        <p>
                                          Chuẩn hóa:{" "}
                                          {testCase.actual?.normalized_values
                                            .map(
                                              (measurement) =>
                                                `${measurement.field}: ${measurement.raw_value}${measurement.raw_unit ?? ""} → ${measurement.normalized_value} ${measurement.normalized_unit}`
                                            )
                                            .join("; ") || "—"}
                                        </p>
                                        <p>
                                          Liên kết:{" "}
                                          {testCase.actual?.relationships
                                            .map(
                                              (relationship) =>
                                                `${relationship.relationship_type} ${relationship.identifier} (${relationship.source_paths.join(", ")})`
                                            )
                                            .join("; ") || "—"}
                                        </p>
                                        <p>
                                          Xung đột:{" "}
                                          {testCase.actual?.conflicts
                                            .map(
                                              (conflict) =>
                                                `${conflict.field}: ${conflict.values.join(" / ")}`
                                            )
                                            .join("; ") || "—"}
                                        </p>
                                        {testCase.actual?.warnings.map(
                                          (warning) => (
                                            <p key={warning}>WARNING: {warning}</p>
                                          )
                                        )}
                                        {testCase.actual?.unknowns.map(
                                          (unknown) => (
                                            <p key={unknown}>UNKNOWN: {unknown}</p>
                                          )
                                        )}
                                        {testCase.actual?.error && (
                                          <p>
                                            {testCase.actual.error.type}:{" "}
                                            {testCase.actual.error.message}
                                          </p>
                                        )}
                                      </td>
                                      <td>
                                        {testCase.evaluation?.checks.map(
                                          (check) => (
                                            <div key={check.id}>
                                              {check.id}: {check.status}
                                            </div>
                                          )
                                        )}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </details>
                        </>
                      );
                    })()}
                  </div>
                )}
                {result.hardware_workbook_analysis.phase1_test_report && (
                  <div>
                    <h4>
                      Kiểm thử Phase 1:{" "}
                      {result.hardware_workbook_analysis.phase1_test_report.status}
                      {" · "}
                      {result.hardware_workbook_analysis.phase1_test_report.passed_count}/
                      {result.hardware_workbook_analysis.phase1_test_report.total_count} PASS
                    </h4>
                    <ul>
                      {result.hardware_workbook_analysis.phase1_test_report.results.map(
                        (test) => (
                          <li key={test.test_id}>
                            <strong>{test.test_id} · {test.status}</strong>
                            {" — "}
                            {test.objective}
                            {test.evidence ? `: ${test.evidence}` : ""}
                          </li>
                        )
                      )}
                    </ul>
                  </div>
                )}
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Worksheet</th>
                        <th>Vai trò</th>
                        <th>Header (dòng)</th>
                        <th>Bản ghi</th>
                        <th>Cột gốc</th>
                        <th>Schema / chuẩn</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.ingestion.sheets.map((sheet) => (
                        <tr key={sheet.name}>
                          <td>{sheet.name}</td>
                          <td>{sheet.role}</td>
                          <td>{sheet.header_row ?? "không có"}</td>
                          <td>
                            {sheet.record_count}
                            {sheet.empty_row_count > 0 &&
                              ` · ${sheet.empty_row_count} dòng trống`}
                          </td>
                          <td>{sheet.source_columns.filter(Boolean).join(", ") || "—"}</td>
                          <td>
                            {sheet.schema_key ?? "—"}
                            {sheet.detected_standards.length > 0 &&
                              ` · ${sheet.detected_standards.join(", ")}`}
                            {sheet.unknown_fields.length > 0 &&
                              ` · chưa ánh xạ: ${sheet.unknown_fields
                                .map((field) => field.source_column)
                                .join(", ")}`}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {Object.entries(
                  result.hardware_workbook_analysis.categories
                ).map(([category, sources]) => (
                  <div key={category}>
                    <h4>{category}</h4>
                    <ul>
                      {sources.map((source, index) => (
                        <li key={`${source.source_sheet}-${index}`}>
                          {source.source_sheet}
                          {source.matched_fields.length > 0 &&
                            ` · trường: ${source.matched_fields.join(", ")}`}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}

                {result.hardware_standards?.detected_standards.length ? (
                  <div>
                    <h4>Tiêu chuẩn và bằng chứng theo sheet</h4>
                    <ul>
                      {result.hardware_standards.detected_standards.map(
                        (standard) => (
                          <li key={standard.id}>
                            <strong>{standard.name}</strong>
                            {standard.source_sheets?.length
                              ? ` · ${standard.source_sheets.join(", ")}`
                              : ""}
                            {standard.evidence?.flatMap((evidence) =>
                              [
                                ...evidence.matched_fields.map((field) => (
                                  <code key={`${standard.id}-${field}`}>
                                    {" "}{field}
                                  </code>
                                )),
                                ...evidence.matched_values.map((value) => (
                                  <code key={`${standard.id}-value-${value}`}>
                                    {" "}{value}
                                  </code>
                                )),
                              ]
                            )}
                          </li>
                        )
                      )}
                    </ul>
                  </div>
                ) : null}

                {result.hardware_workbook_analysis.smbios_structures.length > 0 && (
                  <div>
                    <h4>SMBIOS: phân loại theo structure type</h4>
                    <ul>
                      {result.hardware_workbook_analysis.smbios_structures.map(
                        (structure) => (
                          <li
                            key={`${structure.source_sheet}-${structure.structure_type}`}
                          >
                            {structure.source_sheet} · Type{" "}
                            {structure.structure_type}
                            {structure.structure_names.length > 0 &&
                              ` (${structure.structure_names.join(", ")})`}
                            {" · "}
                            {structure.classification.join(", ")} ·{" "}
                            {structure.record_count} dòng
                          </li>
                        )
                      )}
                    </ul>
                  </div>
                )}

                {result.hardware_workbook_analysis.sensor_readings.length > 0 && (
                  <div className="table-scroll">
                    <h4>Sensor và telemetry đã chuẩn hóa</h4>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Sheet / dòng</th>
                          <th>Nguồn</th>
                          <th>Sensor / loại</th>
                          <th>Giá trị</th>
                          <th>Thiết bị / owner</th>
                          <th>Health / trạng thái</th>
                          <th>Ngưỡng IPMI</th>
                          <th>Thời điểm</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.hardware_workbook_analysis.sensor_readings.map(
                          (sensor, index) => (
                            <tr
                              key={`${sensor.source_sheet}-${sensor.source_row}-${index}`}
                            >
                              <td>{sensor.source_sheet} · {sensor.source_row}</td>
                              <td>{sensor.source_standard}</td>
                              <td>
                                {sensor.sensor_name ?? "—"}
                                {sensor.sensor_type ? ` · ${sensor.sensor_type}` : ""}
                                {sensor.sensor_id ? ` · ${sensor.sensor_id}` : ""}
                              </td>
                              <td>
                                {String(sensor.reading)}
                                {sensor.unit ? ` ${sensor.unit}` : ""}
                                {" · raw: "}
                                {String(sensor.raw_value)}
                                {sensor.raw_unit ? ` ${sensor.raw_unit}` : ""}
                              </td>
                              <td>
                                {[sensor.device, sensor.owner]
                                  .filter(Boolean)
                                  .join(" / ") || "—"}
                              </td>
                              <td>
                                {[sensor.health, sensor.status].filter(Boolean).join(" / ") || "—"}
                              </td>
                              <td>
                                {sensor.lower_critical ?? "—"} –{" "}
                                {sensor.upper_critical ?? "—"}
                              </td>
                              <td>{sensor.timestamp ?? "—"}</td>
                            </tr>
                          )
                        )}
                      </tbody>
                    </table>
                  </div>
                )}

                {result.hardware_workbook_analysis.sheet_profiles.map(
                  (profile) => (
                    <details key={profile.source_sheet}>
                      <summary>
                        Mapping và trường chưa biết · {profile.source_sheet}
                      </summary>
                      {Object.entries(profile.column_mapping).length > 0 && (
                        <ul>
                          {Object.entries(profile.column_mapping).map(
                            ([source, target]) => (
                              <li key={`${profile.source_sheet}-${source}`}>
                                <code>{source}</code> → <code>{target}</code>
                              </li>
                            )
                          )}
                        </ul>
                      )}
                      {profile.unknown_fields.length > 0 && (
                        <p>
                          Giữ nguyên, chưa ánh xạ:{" "}
                          {profile.unknown_fields
                            .map((field) => field.source_column)
                            .join(", ")}
                        </p>
                      )}
                    </details>
                  )
                )}
              </section>
            )}

            {result.hardware_profile && hasHardwareProfileAnalysis(result) && (
              <section className="dashboard-card" id="hardware-knowledge-profile">
                <div className="dashboard-card-header">
                  <div>
                    <h3>Cấu trúc dữ liệu phần cứng</h3>
                  </div>
                  <p>{result.hardware_profile.row_count} dòng dữ liệu</p>
                </div>
                {result.hardware_profile.hardware_categories.length > 0 && (
                  <p>
                    Nhóm dữ liệu:{" "}
                    {result.hardware_profile.hardware_categories
                      .map(hardwareLabel)
                      .join(", ")}
                  </p>
                )}
                {result.hardware_profile.recognized_sensors.length > 0 && (
                  <p>
                    Đã nhận diện{" "}
                    {result.hardware_profile.recognized_sensors.length} loại
                    cảm biến.
                  </p>
                )}
                <details>
                  <summary>Chi tiết cảm biến và cấu trúc trường</summary>
                  {result.hardware_profile.recognized_sensors.length > 0 && (
                    <p>
                      Cảm biến:{" "}
                      {result.hardware_profile.recognized_sensors
                        .map((sensor) => {
                          const domains = sensor.domains
                            ?.map(hardwareLabel)
                            .join(", ");
                          return `${sensor.sensor_raw ?? sensor.sensor_name ?? sensor.sensor_id} (${unitLabel(sensor.unit)})${domains ? ` · ${domains}` : ""}`;
                        })
                        .join("; ")}
                    </p>
                  )}
                  {result.hardware_profile.unit_mappings.length > 0 && (
                    <p>
                      Đơn vị được chuẩn hóa:{" "}
                      {Array.from(
                        new Set(
                          result.hardware_profile.unit_mappings
                            .filter(
                              (unit) =>
                                unit.source_unit.toLocaleLowerCase() !==
                                unit.normalized_unit.toLocaleLowerCase()
                            )
                            .map(
                              (unit) =>
                                `${unit.source_unit} thành ${unitLabel(unit.normalized_unit)}`
                            )
                        )
                      ).join(", ") || "Không cần chuyển đổi thêm."}
                    </p>
                  )}
                  <p>
                    Các trường thuộc nhóm:{" "}
                    {result.hardware_profile.hardware_categories
                      .map(hardwareLabel)
                      .join(", ") || "chưa xác định"}
                  </p>
                  <p>
                    Cột trong tệp:{" "}
                    {result.hardware_profile.raw_columns.join(", ") || "không có"}
                  </p>
                  {Object.keys(result.hardware_profile.column_mapping).length > 0 && (
                    <>
                      <h4>Ánh xạ trường</h4>
                      <ul>
                        {Object.entries(result.hardware_profile.column_mapping).map(
                          ([source, target]) => (
                            <li key={source}>
                              {source} → {hardwareLabel(target)}
                            </li>
                          )
                        )}
                      </ul>
                    </>
                  )}
                  {result.hardware_profile.unknown_fields.length > 0 && (
                    <>
                      <h4>Trường chưa được nhận diện</h4>
                      <ul>
                        {result.hardware_profile.unknown_fields.map((field) => (
                          <li key={field.source_column}>
                            {field.source_column}
                            {field.inferred_type
                              ? ` · kiểu ${
                                  field.inferred_type === "string"
                                    ? "văn bản"
                                    : field.inferred_type === "number"
                                      ? "số"
                                      : field.inferred_type
                                }`
                              : ""}
                            {field.inferred_meaning
                              ? ` · ${
                                  field.inferred_meaning.startsWith("Identifier")
                                    ? "Trường định danh; ý nghĩa cụ thể chưa được xác nhận."
                                    : field.inferred_meaning
                                }`
                              : ""}
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                </details>
                {result.file_profile?.temporal?.has_timestamp && (
                  <p>
                    Thời gian ghi nhận:{" "}
                    {result.file_profile.temporal.timestamp_columns.join(", ")} ·{" "}
                    {result.file_profile.temporal.timestamped_observation_count}/
                    {result.hardware_profile.row_count} dòng có thời điểm ·{" "}
                    {result.file_profile.temporal.invalid_timestamp_count} giá trị
                    thời gian không hợp lệ
                    {result.file_profile.temporal.timezone_status === "missing"
                      ? " · chưa có thông tin múi giờ"
                      : ""}
                  </p>
                )}
                {result.hardware_profile.data_quality && (
                  <>
                    <h4>Chất lượng dữ liệu</h4>
                    <p>
                      {QUALITY_STATUS_LABELS[
                        result.hardware_profile.data_quality.status
                      ] ?? "Chưa đánh giá"}
                      {result.hardware_profile.data_quality.completeness
                        ? ` · Đầy đủ: ${QUALITY_STATUS_LABELS[result.hardware_profile.data_quality.completeness.status] ?? "Chưa đánh giá"}`
                        : ""}
                      {result.hardware_profile.data_quality.validity
                        ? ` · Giá trị: ${QUALITY_STATUS_LABELS[result.hardware_profile.data_quality.validity.status] ?? "Chưa đánh giá"}`
                        : ""}
                    </p>
                    {(result.hardware_profile.data_quality.completeness
                      ?.findings.length ?? 0) > 0 && (
                      <>
                        <h4>Trường còn thiếu</h4>
                        <ul>
                          {result.hardware_profile.data_quality.completeness?.findings.map(
                            (finding, index) => (
                              <li
                                key={`completeness-${finding.source_column ?? "unknown"}-${index}`}
                              >
                                {finding.source_column ?? "Trường không rõ"}:{" "}
                                {finding.count ?? 0} giá trị thiếu
                                {finding.source_rows?.length
                                  ? ` (dòng ${finding.source_rows.join(", ")})`
                                  : ""}
                              </li>
                            )
                          )}
                        </ul>
                      </>
                    )}
                    {(result.hardware_profile.data_quality.validity?.findings.length ??
                      0) > 0 && (
                      <>
                        <h4>Giá trị cần kiểm tra</h4>
                        <ul>
                          {result.hardware_profile.data_quality.validity?.findings.map(
                            (finding, index) => (
                              <li
                                key={`validity-${finding.source_row ?? "unknown"}-${index}`}
                              >
                                Dòng {finding.source_row ?? "—"},{" "}
                                {hardwareLabel(finding.source_column ?? "Giá trị")}:{" "}
                                {String(finding.raw_value ?? "—")}{" "}
                                {finding.type === "percentage_out_of_range"
                                  ? "nằm ngoài khoảng 0–100%"
                                  : finding.type.replaceAll("_", " ")}
                                {finding.severity
                                  ? ` · ${finding.severity === "error" ? "Lỗi" : "Cần kiểm tra"}`
                                  : ""}
                              </li>
                            )
                          )}
                        </ul>
                      </>
                    )}
                    {(result.hardware_profile.data_quality.temporal_integrity
                      ?.invalid_timestamp_count ?? 0) > 0 && (
                      <>
                        <h4>Thời điểm không hợp lệ</h4>
                        <ul>
                          {result.hardware_profile.data_quality.temporal_integrity?.findings
                            .filter(
                              (finding) => finding.type === "invalid_timestamp"
                            )
                            .map((finding, index) => (
                              <li
                                key={`timestamp-${finding.source_row ?? "unknown"}-${index}`}
                              >
                                Dòng {finding.source_row ?? "—"},{" "}
                                {finding.source_column ?? "Timestamp"}:{" "}
                                {String(finding.raw_value ?? "—")}
                              </li>
                            ))}
                        </ul>
                      </>
                    )}
                  </>
                )}
                {result.specialized_hardware_analysis?.analysis_routing && (
                  <details>
                    <summary>
                      Đã chạy{" "}
                      {result.specialized_hardware_analysis.executed_analyzer_ids
                        ?.length ?? 0}{" "}
                      nhóm phân tích
                    </summary>
                    <ul>
                      {result.specialized_hardware_analysis.analysis_routing.decisions
                        .filter((decision) => decision.status === "selected")
                        .map((decision) => (
                          <li key={decision.analyzer_id}>
                            <strong>
                              {hardwareLabel(decision.analyzer_id)}
                            </strong>
                            {decision.matched_fields.length > 0
                              ? `: ${decision.matched_fields
                                  .map(hardwareLabel)
                                  .join(", ")}`
                              : ""}
                          </li>
                        ))}
                    </ul>
                  </details>
                )}
                {(result.hardware_profile.measurement_normalizations?.length ??
                  0) > 0 && (
                  <details>
                    <summary>
                      Giá trị đo ({result.hardware_profile.measurement_normalizations?.length ?? 0})
                    </summary>
                    <ul>
                      {result.hardware_profile.measurement_normalizations
                        ?.slice(0, 20)
                        .map((measurement, index) => (
                          <li
                            key={`${measurement.source_row}-${measurement.source_column}-${index}`}
                          >
                            Dòng {measurement.source_row}
                            {measurement.source_record_id
                              ? ` · ${measurement.source_record_id}`
                              : ""}
                            {measurement.sensor_raw
                              ? ` · ${measurement.sensor_raw}`
                              : ""}
                            {measurement.device_label
                              ? ` · ${measurement.device_label}`
                              : ""}
                            : {formatMeasurementValue(measurement)}
                          </li>
                        ))}
                    </ul>
                    {(result.hardware_profile.measurement_normalizations?.length ??
                      0) > 20 && (
                      <p>
                        Hiển thị 20 giá trị đầu tiên. Dữ liệu đầy đủ vẫn có trong kết quả.
                      </p>
                    )}
                  </details>
                )}
              </section>
            )}

            {result.dataset_classification && (
              <section className="dashboard-card" id="dataset-classification">
                <div className="dashboard-card-header">
                  <div>
                    <h3>Nhận diện dữ liệu</h3>
                  </div>
                  <p>
                    {result.dataset_classification.domain === "unrecognized"
                      ? "Chưa xác định lĩnh vực"
                      : result.dataset_classification.domains
                          .map(hardwareLabel)
                          .join(", ")}
                  </p>
                </div>
                <p>
                  Đã nhận diện{" "}
                  {result.dataset_classification.recognized_fields.length}{" "}
                  trường dữ liệu.
                </p>
                {result.dataset_classification.recognized_fields.length > 0 && (
                  <details>
                    <summary>Xem các trường đã nhận diện</summary>
                    <ul>
                      {result.dataset_classification.recognized_fields.map(
                        (field) => (
                          <li key={field}>{hardwareLabel(field)}</li>
                        )
                      )}
                    </ul>
                  </details>
                )}
                {Object.values(result.dataset_classification.analyses).some(
                  (analysis) => analysis.ready
                ) && (
                  <ul>
                    {Object.entries(
                      result.dataset_classification.analyses
                    )
                      .filter(([, analysis]) => analysis.ready)
                      .map(([name, analysis]) => (
                        <li key={name}>
                          {name === "general"
                            ? "Phân tích tổng quát"
                            : analysis.label}
                        </li>
                      ))}
                  </ul>
                )}
              </section>
            )}

            {getVisibleDomainAnalyses(result).map(
                ([domain, analysis]) => (
                  <section
                    className="dashboard-card"
                    id={`domain-analysis-${domain}`}
                    key={domain}
                  >
                    <div className="dashboard-card-header">
                      <div>
                        <h3>{analysis.title}</h3>
                      </div>
                    </div>
                    <p>
                      {analysis.metrics.matched_records?.value ?? 0} bản ghi
                      {analysis.metrics.numeric_readings
                        ? ` · ${analysis.metrics.numeric_readings.value} giá trị đo dạng số`
                        : ""}
                    </p>
                    {Object.keys(analysis.metrics).length > 0 && (
                      <div className="kpi-grid">
                        {Object.entries(analysis.metrics).map(
                          ([name, metric]) => (
                            <div className="kpi-card" key={name}>
                              <div className="kpi-label">
                                {({
                                  matched_records: "Bản ghi",
                                  unique_sensors: "Cảm biến",
                                  numeric_readings: "Giá trị dạng số",
                                  observed_units: "Đơn vị khác nhau",
                                } as Record<string, string>)[name] ?? hardwareLabel(name)}
                              </div>
                              <div className="kpi-value">
                                {typeof metric.value === "number"
                                  ? metric.value.toLocaleString("vi-VN")
                                  : metric.value}
                              </div>
                              <span className="kpi-unit">
                                {({
                                  records: "bản ghi",
                                  sensors: "cảm biến",
                                  readings: "giá trị",
                                  "unit types": "loại đơn vị",
                                } as Record<string, string>)[metric.unit] ?? metric.unit}
                              </span>
                            </div>
                          )
                        )}
                      </div>
                    )}
                    {![
                      "cpu",
                      "gpu",
                      "memory",
                      "storage",
                      "power_thermal",
                      "telemetry",
                    ].includes(domain) && analysis.limitations.length > 0 && (
                      <ul>
                        {analysis.limitations.slice(0, 5).map((limitation) => (
                          <li key={limitation}>{limitation}</li>
                        ))}
                      </ul>
                    )}
                  </section>
                )
              )}

            <section className="export-report-card">
              <div className="export-report-info">
                <h3>Xuất báo cáo phân tích</h3>
                <p>
                  Chọn nội dung muốn đưa vào PDF/Excel. Mặc định báo cáo đi qua
                  bước duyệt; Admin có thể bật xuất trực tiếp để kiểm thử.
                </p>
              </div>
              {directExportEnabled && (
                <fieldset className="export-report-scope">
                  <legend>Phạm vi báo cáo trực tiếp</legend>
                  {exportScopeLoading && (
                    <p>Đang tải Organization và Plant...</p>
                  )}
                  {exportScopeError && (
                    <p className="export-report-scope-error" role="alert">
                      {exportScopeError}
                    </p>
                  )}
                  {!exportScopeLoading &&
                    !exportScopeError &&
                    (!exportOrganizations.length || !accessiblePlants.length) && (
                      <p>
                        Chưa có Organization hoặc Plant được cấp quyền. Hãy{" "}
                        <Link href="/monitoring">
                          tạo phạm vi trong mục Giám sát
                        </Link>{" "}
                        hoặc nhờ Admin cấp quyền.
                      </p>
                    )}
                  <div className="export-report-scope-fields">
                    <label>
                      Organization
                      <select
                        value={exportOrganizationId}
                        onChange={(event) => {
                          setExportOrganizationId(event.target.value);
                          setExportPlantId("");
                        }}
                        disabled={
                          exportScopeLoading ||
                          Boolean(exportScopeError) ||
                          exportOrganizations.length === 0
                        }
                      >
                        <option value="">Chọn Organization</option>
                        {exportOrganizations.map((organization) => (
                          <option
                            key={organization.id}
                            value={organization.id}
                          >
                            {organization.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Plant
                      <select
                        value={exportPlantId}
                        onChange={(event) =>
                          setExportPlantId(event.target.value)
                        }
                        disabled={
                          exportScopeLoading ||
                          Boolean(exportScopeError) ||
                          !exportOrganizationId ||
                          exportablePlants.length === 0
                        }
                      >
                        <option value="">Chọn Plant</option>
                        {exportablePlants.map((plant) => (
                          <option key={plant.id} value={plant.id}>
                            {plant.name}
                            {plant.factory_name
                              ? ` — ${plant.factory_name}`
                              : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  {exportOrganizationId &&
                    !exportScopeLoading &&
                    !exportScopeError &&
                    !exportablePlants.length && (
                      <p>
                        Organization này chưa có Plant được cấp quyền.
                      </p>
                    )}
                </fieldset>
              )}
              <fieldset className="export-report-sections">
                <legend>
                  Mục đưa vào file ({selectedExportSections.length} đã chọn)
                </legend>
                <div className="export-report-section-options">
                  {result &&
                    getAvailableExportSections(result).map((sectionKey) => {
                      const section = EXPORT_SECTION_LABELS.find(
                        (item) => item.key === sectionKey
                      );
                      if (!section) return null;
                      return (
                        <label key={section.key}>
                          <input
                            type="checkbox"
                            checked={selectedExportSections.includes(
                              section.key
                            )}
                            onChange={(event) => {
                              setSelectedExportSections((current) =>
                                event.target.checked
                                  ? [...current, section.key]
                                  : current.filter(
                                      (key) => key !== section.key
                                    )
                              );
                            }}
                          />
                          {section.label}
                        </label>
                      );
                    })}
                </div>
              </fieldset>
              <div className="export-report-actions">
                <button
                  type="button"
                  className="export-report-button"
                  onClick={() => handleExportReport("pdf")}
                  disabled={
                    exportingFormat !== null ||
                    selectedExportSections.length === 0 ||
                    (directExportEnabled &&
                      (!exportOrganizationId ||
                        !exportPlantId ||
                        exportScopeLoading ||
                        Boolean(exportScopeError)))
                  }
                >
                  {exportingFormat === "pdf"
                    ? "Đang tạo PDF..."
                    : "Tải PDF"}
                </button>
                <button
                  type="button"
                  className="export-report-button"
                  onClick={() => handleExportReport("xlsx")}
                  disabled={
                    exportingFormat !== null ||
                    selectedExportSections.length === 0 ||
                    (directExportEnabled &&
                      (!exportOrganizationId ||
                        !exportPlantId ||
                        exportScopeLoading ||
                        Boolean(exportScopeError)))
                  }
                >
                  {exportingFormat === "xlsx"
                    ? "Đang tạo Excel..."
                    : "Tải Excel"}
                </button>
              </div>
              {exportError && (
                <div className="error-box" role="alert">
                  <strong>Lỗi xuất báo cáo</strong>
                  <span>{exportError}</span>
                </div>
              )}
            </section>

            {(comparisonModels.length >= 2 ||
              hardwareModelColumns.length > 0 ||
              comparison !== null) && (
              <section
                className="dashboard-card model-comparison-card"
                id="model-comparison"
              >
              <div className="dashboard-card-header">
                <div>
                  <h3>So sánh thiết bị</h3>
                </div>
                <p>Đối chiếu chỉ số hoặc thông số thiết bị</p>
              </div>

              {comparisonModels.length < 2 &&
                hardwareModelColumns.length === 0 && (
                  <p className="comparison-empty">
                    {!comparisonModels.length
                      ? "Không tìm thấy dữ liệu model hợp lệ trong dataset."
                      : "Cần ít nhất hai model có dữ liệu hợp lệ để so sánh."}
                  </p>
                )}

              {comparisonModels.length >= 2 && (
                <div className="comparison-controls">
                  <fieldset className="comparison-model-options">
                    <legend>
                      Chọn model cần so sánh ({selectedModels.length}/
                      {comparisonModels.length})
                    </legend>
                    {comparisonModels.map((model) => (
                      <label key={model}>
                        <input
                          type="checkbox"
                          checked={selectedModels.includes(model)}
                          onChange={(event) => {
                            setSelectedModels((current) =>
                              event.target.checked
                                ? [...current, model]
                                : current.filter((item) => item !== model)
                            );
                            setComparison(null);
                            setComparisonPage(0);
                            setComparisonError("");
                          }}
                        />
                        <span>{model}</span>
                      </label>
                    ))}
                  </fieldset>
                  <button
                    type="button"
                    className="comparison-button"
                    onClick={() => void handleCompare()}
                    disabled={comparisonLoading || selectedModels.length < 2}
                  >
                    {comparisonLoading
                      ? "Đang so sánh..."
                      : `So sánh ${selectedModels.length} model`}
                  </button>
                </div>
              )}

              {hardwareModelColumns.length > 0 && (
                <div className="comparison-controls">
                  <label className="comparison-model-options">
                    <span>
                      So sánh thông số phần cứng. Nhập tên chính xác từ cột
                      model trong file ({hardwareModelColumns.join(", ")}).
                    </span>
                    <textarea
                      value={manualComparisonModels}
                      onChange={(event) => {
                        setManualComparisonModels(event.target.value);
                        setComparison(null);
                        setComparisonPage(0);
                        setComparisonError("");
                      }}
                      rows={3}
                      placeholder={"Xeon W5-2455X\nXeon W3-2435"}
                    />
                  </label>
                  <button
                    type="button"
                    className="comparison-button"
                    disabled={comparisonLoading}
                    onClick={() => {
                      const requestedModels = manualComparisonModels
                        .split(/[\n,]/)
                        .map((model) => model.trim())
                        .filter(Boolean);
                      setSelectedModels(requestedModels);
                      void handleCompare(requestedModels);
                    }}
                  >
                    So sánh thông số
                  </button>
                </div>
              )}

              {selectedModels.length < 2 && comparisonModels.length >= 2 && (
                <p className="comparison-hint">
                  Chọn ít nhất hai model; số lượng tối đa bằng số model có
                  trong file phân tích.
                </p>
              )}

              {comparisonError && (
                <div className="error-box comparison-error">
                  <strong>Không thể so sánh</strong>
                  <span>{comparisonError}</span>
                </div>
              )}

              {comparisonLoading && (
                <div
                  className="comparison-loading"
                  role="status"
                  aria-live="polite"
                >
                  <span className="spinner" />
                  Đang đối chiếu dữ liệu và tạo nhận xét nếu phù hợp...
                </div>
              )}

              {comparison && !comparisonLoading && (
                comparison.analysis_type === "hardware_inventory_comparison" ? (
                  <>
                    <div className="comparison-conclusion">
                      <strong>
                        So sánh thông số {comparison.comparison_scope}
                      </strong>
                      <p>
                        {comparison.summary} Cột model:{" "}
                        {comparison.model_column}.
                      </p>
                    </div>

                    <div className="comparison-chart">
                      {comparison.model_results.map((model) => (
                        <div
                          className="comparison-chart-metric"
                          key={model.name}
                        >
                          <div className="comparison-chart-title">
                            <strong>
                              {model.name} · {model.record_count} bản ghi
                            </strong>
                          </div>
                          {model.records.map((record) => (
                            <div
                              className="comparison-bar-row"
                              key={record.source_row}
                            >
                              <span>Dòng nguồn {record.source_row}</span>
                              <div>
                                {Object.entries(record.attributes).map(
                                  ([attribute, value]) => (
                                    <div key={attribute}>
                                      <strong>{attribute}: </strong>
                                      {value === null || value === undefined
                                        ? "Không có dữ liệu"
                                        : String(value)}
                                    </div>
                                  )
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      ))}
                    </div>

                    {comparison.comparisons.map((pair) => (
                      <div
                        className="comparison-chart-metric"
                        key={`${pair.model_a}-${pair.model_b}`}
                      >
                        <div className="comparison-chart-title">
                          <strong>
                            {pair.model_a} ↔ {pair.model_b}
                          </strong>
                        </div>
                        {pair.differences.length ? (
                          <div>
                            {pair.differences.map((difference) => (
                              <div
                                className="comparison-bar-row"
                                key={difference.attribute}
                              >
                                <span>{difference.attribute}</span>
                                <strong>
                                  {pair.model_a}:{" "}
                                  {difference.model_a_values.length
                                  ? difference.model_a_values
                                      .map(String)
                                      .join(", ")
                                    : "Không có dữ liệu"}
                                  <br />
                                  {pair.model_b}:{" "}
                                  {difference.model_b_values.length
                                  ? difference.model_b_values
                                      .map(String)
                                      .join(", ")
                                    : "Không có dữ liệu"}
                                </strong>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <p className="comparison-hint">
                            Không có khác biệt xác định được từ các thuộc tính
                            có dữ liệu.
                          </p>
                        )}
                        <p className="comparison-hint">
                          Dòng nguồn:{" "}
                          {comparison.model_results
                            .filter((model) =>
                              model.name === pair.model_a ||
                              model.name === pair.model_b
                            )
                            .map(
                              (model) =>
                                `${model.name}: ${model.records
                                  .map((record) => record.source_row)
                                  .join(", ")}`
                            )
                            .join(" · ")}
                        </p>
                      </div>
                    ))}

                    <ul className="comparison-hint">
                      {comparison.limitations.map((limitation) => (
                        <li key={limitation}>{limitation}</li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <>
                    <div className="comparison-conclusion">
                      <strong>
                        {comparison.rate_comparison_status ===
                        "insufficient_production"
                          ? "Chưa thể so sánh tỷ lệ lỗi của tất cả model"
                          : comparison.higher_defect_rate_model
                            ? `${comparison.higher_defect_rate_model} có tỷ lệ lỗi cao nhất`
                            : "Tỷ lệ lỗi của các model bằng nhau"}
                      </strong>
                      <p>
                        {comparison.rate_comparison_status ===
                        "insufficient_production"
                          ? "Production bằng 0 ở ít nhất một model nên không thể so sánh đầy đủ tỷ lệ lỗi."
                          : `Các chênh lệch tỷ lệ lỗi được tính so với model mốc ${comparison.model_results[0].name} và hiển thị bên dưới.`}
                      </p>
                    </div>

                    <div className="comparison-chart">
                      {comparisonMetrics.map((metric) => {
                        const maxValue = comparison.model_results.reduce(
                          (maximum, model) =>
                            Math.max(maximum, metric.getValue(model) || 0),
                          1
                        );

                        return (
                          <div
                            className="comparison-chart-metric"
                            key={metric.key}
                          >
                            <div className="comparison-chart-title">
                              <strong>{metric.label}</strong>
                              <span>
                                Giá trị và chênh lệch so với model đầu tiên
                              </span>
                            </div>
                            {comparisonPageModels.map((model, pageIndex) => {
                              const index =
                                comparisonPage * comparisonPageSize +
                                pageIndex;
                              const value = metric.getValue(model);
                              const numericValue = value || 0;
                              const compared = comparisonByModel.get(
                                model.name
                              );
                              const difference =
                                index === 0
                                  ? null
                                  : compared?.differences[
                                      metric.differenceKey
                                    ] ?? null;

                              return (
                                <div
                                  className="comparison-bar-row"
                                  key={model.name}
                                >
                                  <span>
                                    {model.name}
                                    {index === 0 ? " · Mốc" : ""}
                                  </span>
                                  <div className="comparison-bar-track">
                                    <div
                                      className={
                                        index === 0
                                          ? "comparison-bar comparison-bar-a"
                                          : "comparison-bar comparison-bar-b"
                                      }
                                      style={{
                                        width: `${
                                          (numericValue / maxValue) * 100
                                        }%`,
                                      }}
                                    />
                                  </div>
                                  <strong>
                                    {formatComparisonValue(value, metric.unit)}
                                    {index > 0 && (
                                      <small className="comparison-row-difference">
                                        Δ{" "}
                                        {formatComparisonValue(
                                          difference,
                                          metric.key === "defect_rate"
                                            ? "điểm %"
                                            : metric.unit
                                        )}
                                      </small>
                                    )}
                                  </strong>
                                </div>
                              );
                            })}
                          </div>
                        );
                      })}
                    </div>
                    {comparisonPageCount > 1 && (
                      <div className="comparison-pagination">
                        <span>
                          Hiển thị {comparisonPage * comparisonPageSize + 1}–
                          {Math.min(
                            (comparisonPage + 1) * comparisonPageSize,
                            comparison.model_results.length
                          )}{" "}
                          / {comparison.model_results.length} model
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setComparisonPage((current) =>
                              Math.max(0, current - 1)
                            )
                          }
                          disabled={comparisonPage === 0}
                        >
                          Trước
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setComparisonPage((current) =>
                              Math.min(
                                comparisonPageCount - 1,
                                current + 1
                              )
                            )
                          }
                          disabled={
                            comparisonPage >= comparisonPageCount - 1
                          }
                        >
                          Tiếp
                        </button>
                      </div>
                    )}

                    {comparison.ai_analysis ? (
                      <div className="comparison-ai">
                        <span>AI INSIGHT</span>
                        <p>{comparison.ai_analysis.summary}</p>
                        <ul>
                          {comparison.ai_analysis.investigation_points.map(
                            (point, index) => (
                              <li key={`${index}-${point}`}>{point}</li>
                            )
                          )}
                        </ul>
                      </div>
                    ) : (
                      <div className="comparison-ai comparison-ai-unavailable">
                        <span>AI INSIGHT</span>
                        <p>
                          {comparison.ai_error ||
                            "Nhận xét AI hiện không khả dụng."}
                        </p>
                      </div>
                    )}
                  </>
                )
              )}
              </section>
            )}


            {/* -------------------------------- */}
            {/* KPI Cards */}
            {/* -------------------------------- */}

            {(hasKpiValue(totalProduction) ||
              hasKpiValue(defectRate) ||
              hasKpiValue(totalDowntime) ||
              hasKpiValue(productCount)) && (
              <section className="kpi-grid">
                {hasKpiValue(totalProduction) && (
                  <KPICard
                    label="Tổng sản lượng"
                    value={Number(totalProduction.value).toLocaleString(
                      "vi-VN"
                    )}
                    unit={totalProduction.unit || "đơn vị"}
                    description={totalProduction.description}
                  />
                )}

                {hasKpiValue(defectRate) && (
                  <KPICard
                    label="Tỷ lệ lỗi"
                    value={Number(defectRate.value).toLocaleString("vi-VN", {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2,
                    })}
                    unit={defectRate.unit || "%"}
                    description={defectRate.description}
                  />
                )}

                {hasKpiValue(totalDowntime) && (
                  <KPICard
                    label="Tổng downtime"
                    value={Number(totalDowntime.value).toLocaleString(
                      "vi-VN"
                    )}
                    unit={totalDowntime.unit || "phút"}
                    description={totalDowntime.description}
                  />
                )}

                {hasKpiValue(productCount) && (
                  <KPICard
                    label="Số sản phẩm"
                    value={Number(productCount.value).toString()}
                    unit={productCount.unit || "sản phẩm"}
                  />
                )}
              </section>
            )}



            {/* -------------------------------- */}
            {/* Data Quality */}
            {/* -------------------------------- */}

            {hasManufacturingQualityAnalysis(result) && (
              <DataQualityCard
                dataQuality={result.data_quality}
                dataProcessing={result.data_processing}
                hasDefectTypeData={result.data_scope.has_defect_type_data}
              />
            )}



            {/* -------------------------------- */}
            {/* Daily production */}
            {/* -------------------------------- */}

            {result.daily_production.length >
              0 && (
              <section className="dashboard-card">

                <div className="dashboard-card-header">

                  <div>

                    <span>
                      03
                    </span>

                    <h3>
                      Sản lượng theo ngày
                    </h3>

                  </div>

                  <p>
                    Production output
                  </p>

                </div>



                <div className="daily-chart">

                  {result.daily_production.map(
                    (item) => {

                      const height =
                        maxDailyProduction >
                        0
                          ? Math.max(
                              8,
                              (
                                item.production /
                                maxDailyProduction
                              ) * 100
                            )
                          : 0;

                      return (
                        <div
                          className="chart-column"
                          key={item.date}
                        >

                          <div className="chart-value">
                            {item.production.toLocaleString(
                              "vi-VN"
                            )}
                          </div>

                          <div className="chart-bar-wrapper">

                            <div
                              className="chart-bar"
                              style={{
                                height:
                                  `${height}%`,
                              }}
                            />

                          </div>

                          <div className="chart-date">
                            {formatDate(
                              item.date
                            )}
                          </div>

                        </div>
                      );
                    }
                  )}

                </div>

              </section>
            )}



            {/* -------------------------------- */}
            {/* Product */}
            {/* -------------------------------- */}

            {result.product_performance.length >
              0 && (
              <PerformanceTable
                number="04"
                title="Phân tích theo sản phẩm"
                subtitle="Product performance"
                items={
                  result.product_performance
                }
                field="product"
              />
            )}



            {/* -------------------------------- */}
            {/* Model */}
            {/* -------------------------------- */}

            {result.model_performance.length >
              0 && (
              <PerformanceTable
                number="05"
                title="Phân tích theo model"
                subtitle="Model performance"
                items={
                  result.model_performance
                }
                field="model"
              />
            )}



            {/* -------------------------------- */}
            {/* Component */}
            {/* -------------------------------- */}

            {result.component_performance.length >
              0 && (
              <PerformanceTable
                number="06"
                title="Phân tích theo linh kiện"
                subtitle="Component performance"
                items={
                  result.component_performance
                }
                field="component"
              />
            )}



            {/* -------------------------------- */}
            {/* Supplier */}
            {/* -------------------------------- */}

            {result.supplier_performance.length >
              0 && (
              <PerformanceTable
                number="07"
                title="Phân tích theo nhà cung cấp"
                subtitle="Supplier performance"
                items={
                  result.supplier_performance
                }
                field="supplier"
              />
            )}



            {/* -------------------------------- */}
            {/* Batch */}
            {/* -------------------------------- */}

            {result.batch_performance.length >
              0 && (
              <PerformanceTable
                number="08"
                title="Phân tích theo lô sản xuất"
                subtitle="Batch performance"
                items={
                  result.batch_performance
                }
                field="batch"
              />
            )}



            {/* -------------------------------- */}
            {/* Defect types */}
            {/* -------------------------------- */}

            {result.defect_type_analysis.length >
              0 && (
              <section className="dashboard-card">

                <div className="dashboard-card-header">

                  <div>

                    <span>
                      09
                    </span>

                    <h3>
                      Phân tích loại lỗi
                    </h3>

                  </div>

                  <p>
                    Defect type analysis
                  </p>

                </div>



                <div className="machine-table-wrapper">

                  <table className="machine-table">

                    <thead>

                      <tr>

                        <th>
                          Defect type
                        </th>

                        <th>
                          Defects
                        </th>

                      </tr>

                    </thead>

                    <tbody>

                      {result.defect_type_analysis.map(
                        (item) => (
                          <tr
                            key={
                              item.defect_type
                            }
                          >

                            <td>
                              <strong>
                                {
                                  item.defect_type
                                }
                              </strong>
                            </td>

                            <td>
                              {item.defects.toLocaleString(
                                "vi-VN"
                              )}
                            </td>

                          </tr>
                        )
                      )}

                    </tbody>

                  </table>

                </div>

              </section>
            )}



            {/* -------------------------------- */}
            {/* AI Insights */}
            {/* -------------------------------- */}

            {((result.insights.length > 0 && !isHardwareAnalysis) ||
              result.warnings.length > 0) && (
              <section className="ai-grid">
                {result.insights.length > 0 && !isHardwareAnalysis && (
                  <AISection
                    title="Nhận định"
                    items={result.insights}
                    className="insights"
                  />
                )}
                {result.warnings.length > 0 && (
                  <AISection
                    title="Cảnh báo và giới hạn"
                    items={result.warnings.map(formatHardwareWarning)}
                    className="warnings"
                  />
                )}
              </section>
            )}



            {/* -------------------------------- */}
            {/* Recommendations */}
            {/* -------------------------------- */}

            {result.recommendations.length > 0 && (
              <AISection
                title="Khuyến nghị"
                items={result.recommendations}
                className="recommendations"
              />
            )}

            {/* -------------------------------- */}
            {/* AI Deep Analysis */}
            {/* -------------------------------- */}

            {canShowManufacturingDeepAnalysis(result) && (
            <section className="ai-deep-analysis">

              <div className="ai-deep-header">
                <div>
                  <div className="result-label">
                    PHÂN TÍCH CHUYÊN SÂU
                  </div>

                  <h2>
                    Phân tích sản xuất chuyên sâu
                  </h2>

                  <p>
                    Phân tích chuyên sâu dựa trên KPI, chất lượng dữ liệu
                    và các chỉ số vận hành đã được hệ thống tính toán.
                  </p>
                </div>

                <div className="ai-deep-badge">
                  <span className="ai-deep-status-dot" />
                  Nhận định tự động
                </div>
              </div>

              <AIAnalysisSection
                number="13"
                title="Tóm tắt điều hành"
                subtitle="Executive summary"
                analysis={result.ai_analysis.executive_summary}
              />

              {result.dataset_classification?.analyses.production?.ready && (
                <AIAnalysisSection
                  number="14"
                  title="Phân tích sản xuất"
                  subtitle="Production analysis"
                  analysis={result.ai_analysis.production_analysis}
                />
              )}

              {(result.dataset_classification?.analyses.quality?.ready ||
                result.data_scope.has_defect_data) && (
                <AIAnalysisSection
                  number="15"
                  title="Phân tích chất lượng"
                  subtitle="Quality analysis"
                  analysis={result.ai_analysis.quality_analysis}
                />
              )}

              {result.data_scope.has_component_data && (
                <AIAnalysisSection
                  number="16"
                  title="Phân tích linh kiện"
                  subtitle="Component analysis"
                  analysis={result.ai_analysis.component_analysis}
                />
              )}

              {result.data_scope.has_supplier_data && (
                <AIAnalysisSection
                  number="17"
                  title="Phân tích nhà cung cấp"
                  subtitle="Supplier analysis"
                  analysis={result.ai_analysis.supplier_analysis}
                />
              )}

              {result.data_scope.has_batch_data && (
                <AIAnalysisSection
                  number="18"
                  title="Phân tích lô sản xuất"
                  subtitle="Batch analysis"
                  analysis={result.ai_analysis.batch_analysis}
                />
              )}

              {result.data_scope.has_downtime_data && (
                <AIAnalysisSection
                  number="19"
                  title="Phân tích downtime"
                  subtitle="Downtime analysis"
                  analysis={result.ai_analysis.downtime_analysis}
                />
              )}

              {result.anomaly_analysis.status === "completed" &&
                Object.values(result.anomaly_analysis.findings).some(
                  Boolean
                ) && (
                  <AnomalyHighlightsSection
                    number="20"
                    anomalyAnalysis={result.anomaly_analysis}
                  />
                )}

              {result.ai_analysis.risk_areas.length > 0 && (
                <RiskAreasSection
                  number="21"
                  risks={result.ai_analysis.risk_areas}
                />
              )}

              {result.ai_analysis.recommended_actions.length > 0 && (
                <RecommendedActionsSection
                  number="22"
                  actions={result.ai_analysis.recommended_actions}
                />
              )}

            </section>
            )}

            {(result.custom_prompt_response ||
              result.custom_prompt_error) && (
              <section className="ai-deep-analysis custom-prompt-answer">
                <div className="ai-deep-header">
                  <div>
                    <div className="result-label">
                      {result.custom_prompt_used &&
                      result.custom_prompt_used !== customPrompt.trim()
                        ? "NHẬN ĐỊNH PHẦN CỨNG"
                        : "PHÂN TÍCH THEO YÊU CẦU"}
                    </div>
                    <h2>
                      {result.custom_prompt_used &&
                      result.custom_prompt_used !== customPrompt.trim()
                        ? "Tổng quan phần cứng"
                        : "Phân tích theo yêu cầu của bạn"}
                    </h2>
                    <p>
                      {result.custom_prompt_used &&
                      result.custom_prompt_used !== customPrompt.trim()
                        ? "Tổng hợp dựa trên dữ liệu và các phép đo trong tệp."
                        : result.custom_prompt_used ?? customPrompt}
                    </p>
                  </div>
                  <div className="ai-deep-badge">
                    <span className="ai-deep-status-dot" />
                    {result.ai_status === "temporarily_unavailable"
                      ? `Dịch vụ nhận định đang bận${result.ai_error_code ? ` (${result.ai_error_code})` : ""}`
                      : result.ai_status === "not_configured"
                        ? "Chưa cấu hình dịch vụ nhận định"
                        : result.ai_status === "error"
                          ? `Không tạo được nhận định${result.ai_error_code ? ` (${result.ai_error_code})` : ""}`
                          : "Đã tạo nhận định"}
                  </div>
                </div>
                {result.custom_prompt_response ? (
                  <AIResponseText>{result.custom_prompt_response}</AIResponseText>
                ) : (
                  <p className="error-box">
                    {result.custom_prompt_error}
                  </p>
                )}
              </section>
            )}



            {/* -------------------------------- */}
            {/* Footer */}
            {/* -------------------------------- */}

            <div className="dashboard-footer">

              <span>
                Báo cáo tạo bởi HardwareAI
              </span>

              <button
                type="button"
                onClick={() =>
                  window.scrollTo({
                    top: 0,
                    behavior: "smooth",
                  })
                }
              >
                Phân tích tệp khác
              </button>

            </div>

          </section>
        )}

      </div>

    </main>
  );
}



function formatTrendValue(
  value: number | null | undefined,
  suffix = ""
) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${value.toLocaleString("vi-VN", {
    maximumFractionDigits: 2,
  })}${suffix}`;
}

function trendMetricLabel(metric: TrendMetric) {
  const labels: Record<TrendMetric, string> = {
    production: "Sản lượng",
    defects: "Số lỗi",
    defect_rate: "Tỷ lệ lỗi",
    downtime: "Downtime",
  };
  return labels[metric];
}

function trendDirectionLabel(direction: TrendDirection) {
  const labels: Record<TrendDirection, string> = {
    increasing: "Tăng",
    decreasing: "Giảm",
    unchanged: "Ổn định",
    fluctuating: "Dao động",
    insufficient_data: "Chưa đủ dữ liệu",
  };
  return labels[direction];
}

function formatPeriod(period: string) {
  return new Date(`${period}T00:00:00`).toLocaleDateString("vi-VN");
}

function EvidenceReferences({
  evidenceIds,
  evidence,
}: {
  evidenceIds: string[];
  evidence: Record<string, TrendEvidence>;
}) {
  if (evidenceIds.length === 0) {
    return null;
  }

  return (
    <div className="trend-evidence-refs" aria-label="Bằng chứng dữ liệu">
      {evidenceIds.map((id) => (
        <span key={id} title={evidence[id]?.message ?? id}>
          {id}
        </span>
      ))}
    </div>
  );
}

function HardwareTrendDashboard({
  result,
}: {
  result: HardwareTrendResult;
}) {
  const series = result.time_series;
  const maxProduction = Math.max(
    0,
    ...series.map((point) => point.production)
  );
  const maxDefectRate = Math.max(
    0,
    ...series.map((point) => point.defect_rate ?? 0)
  );
  const ai = result.ai_analysis;
  const dimensionLabels: Record<TrendDimensionName, string> = {
    Model: "Model",
    Supplier: "Nhà cung cấp",
    Batch: "Batch",
  };
  const dimensionEntries = (
    ["Model", "Supplier", "Batch"] as const
  ).flatMap((dimension) => {
    const trend = result.dimension_trends[dimension];
    return trend ? [{ dimension, trend }] : [];
  });
  const chartMetrics: {
    key: TrendMetric;
    label: string;
    suffix: string;
    max: number;
    value: (point: TrendSeriesPoint) => number | null;
  }[] = [
    {
      key: "production",
      label: "Sản lượng",
      suffix: "",
      max: maxProduction,
      value: (point) => point.production,
    },
    {
      key: "defects",
      label: "Số lỗi",
      suffix: "",
      max: Math.max(0, ...series.map((point) => point.defects)),
      value: (point) => point.defects,
    },
    {
      key: "defect_rate",
      label: "Tỷ lệ lỗi",
      suffix: "%",
      max: maxDefectRate,
      value: (point) => point.defect_rate,
    },
    {
      key: "downtime",
      label: "Downtime",
      suffix: "",
      max: Math.max(0, ...series.map((point) => point.downtime)),
      value: (point) => point.downtime,
    },
  ];

  return (
    <section className="trend-dashboard">
      <div className="dashboard-heading trend-dashboard-heading">
        <div>
          <div className="result-label">PRODUCTION TRENDS</div>
          <h2>Xu hướng sản xuất</h2>
          <p>
            Theo{" "}
            {result.granularity === "day"
              ? "ngày"
              : result.granularity === "week"
                ? "tuần ISO (bắt đầu thứ Hai)"
                : "tháng"}
            {result.requested_range.start_date &&
              ` · từ ${formatPeriod(result.requested_range.start_date)}`}
            {result.requested_range.end_date &&
              ` đến ${formatPeriod(result.requested_range.end_date)}`}
          </p>
        </div>
        <span
          className={`trend-status ${
            result.status === "completed_with_warnings"
              ? "trend-status-warning"
              : ""
          }`}
        >
          {result.status === "completed_with_warnings"
            ? "Có cảnh báo dữ liệu"
            : "Hoàn tất"}
        </span>
      </div>

      <div className="trend-kpi-grid">
        {[
          {
            label: "Tổng sản lượng",
            value: formatTrendValue(result.summary.totals.production),
            trend: result.summary.overall_trends.production,
          },
          {
            label: "Tổng số lỗi",
            value: formatTrendValue(result.summary.totals.defects),
            trend: result.summary.overall_trends.defects,
          },
          {
            label: "Tỷ lệ lỗi tổng thể",
            value: formatTrendValue(result.summary.totals.defect_rate, "%"),
            trend: result.summary.overall_trends.defect_rate,
          },
          {
            label: "Tổng downtime",
            value: formatTrendValue(result.summary.totals.downtime),
            trend: result.summary.overall_trends.downtime,
          },
        ].map((item) => (
          <article className="trend-kpi" key={item.label}>
            <span>{item.label}</span>
            <strong>{item.value}</strong>
            <small
              className={`trend-direction trend-direction-${item.trend.direction}`}
            >
              {trendDirectionLabel(item.trend.direction)}
              {item.trend.absolute_change !== null &&
                item.trend.direction !== "insufficient_data" &&
                ` · Δ ${formatTrendValue(item.trend.absolute_change)}${
                  item.label === "Tỷ lệ lỗi tổng thể" ? " điểm %" : ""
                }`}
            </small>
          </article>
        ))}
      </div>

      {result.warnings.length > 0 && (
        <div className="trend-warning-list">
          <strong>Lưu ý chất lượng dữ liệu</strong>
          <ul>
            {result.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="trend-record-summary">
        <span>
          {result.summary.rows_used.toLocaleString("vi-VN")} dòng dùng cho
          Production
        </span>
        <span>
          {result.summary.rows_excluded.toLocaleString("vi-VN")} dòng không
          hợp lệ cho Production
        </span>
        <span>
          {result.summary.periods_count.toLocaleString("vi-VN")} kỳ có dữ liệu
        </span>
        {(result.summary.invalid_date_rows > 0 ||
          result.summary.missing_date_rows > 0) && (
          <span>
            {result.summary.invalid_date_rows +
              result.summary.missing_date_rows}{" "}
            dòng không xếp được theo ngày
          </span>
        )}
      </div>
      <div
        className="trend-record-metrics"
        aria-label="Số dòng được dùng và loại trừ theo chỉ tiêu"
      >
        {[
          ["production", "Sản lượng"],
          ["defects", "Số lỗi"],
          ["defect_rate", "Tỷ lệ lỗi"],
          ["downtime", "Downtime"],
        ].map(([metric, label]) => (
          <div className="trend-record-metric" key={metric}>
            <strong>{label}</strong>
            <span>
              {result.summary.records_used[
                metric as keyof typeof result.summary.records_used
              ].toLocaleString("vi-VN")}{" "}
              dòng dùng
            </span>
            <span>
              {result.summary.records_excluded[
                metric as keyof typeof result.summary.records_used
              ].toLocaleString("vi-VN")}{" "}
              dòng loại trừ
            </span>
          </div>
        ))}
      </div>

      <section className="dashboard-card trend-chart-card">
        <div className="dashboard-card-header">
          <div>
            <span>03</span>
            <h3>Biểu đồ theo kỳ</h3>
          </div>
          <p>Chỉ hiển thị kỳ có dữ liệu; không tự điền kỳ trống bằng 0</p>
        </div>
        {series.length === 0 ? (
          <div className="trend-empty-state">
            Không có bản ghi hợp lệ trong khoảng thời gian đã chọn.
          </div>
        ) : (
          <div className="trend-chart-grid">
            {chartMetrics.map((metric) => (
              <div className="trend-chart" key={metric.key}>
                <h4>{metric.label}</h4>
                <div className="trend-chart-plot">
                  {series.map((point) => {
                    const value = metric.value(point);
                    const height =
                      value !== null && metric.max > 0
                        ? Math.max(4, (value / metric.max) * 100)
                        : 0;
                    return (
                      <div
                        className="trend-chart-column"
                        key={`${metric.key}-${point.period_start}`}
                      >
                        <strong>
                          {formatTrendValue(value, metric.suffix)}
                        </strong>
                        <div className="trend-chart-track">
                          <div
                            className={`trend-chart-bar trend-${metric.key}-bar`}
                            style={{ height: `${height}%` }}
                          />
                        </div>
                        <span>{formatPeriod(point.period_start)}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
        {series.length > 0 && (
          <div className="trend-series-table-wrapper">
            <table className="machine-table trend-series-table">
              <thead>
                <tr>
                  <th>Kỳ</th>
                  <th>Sản lượng</th>
                  <th>Số lỗi</th>
                  <th>Tỷ lệ lỗi</th>
                  <th>Downtime</th>
                  <th>Dòng dùng / tổng</th>
                </tr>
              </thead>
              <tbody>
                {series.map((point) => (
                  <tr key={`table-${point.period_start}`}>
                    <td>{formatPeriod(point.period_start)}</td>
                    <td>{formatTrendValue(point.production)}</td>
                    <td>{formatTrendValue(point.defects)}</td>
                    <td>{formatTrendValue(point.defect_rate, "%")}</td>
                    <td>{formatTrendValue(point.downtime)}</td>
                    <td>
                      {point.rows_used} / {point.rows_in_period}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="dashboard-card trend-changes-card">
        <div className="dashboard-card-header">
          <div>
            <span>04</span>
            <h3>Biến động giữa các kỳ</h3>
          </div>
          <p>Tỷ lệ lỗi chênh lệch được biểu thị theo điểm phần trăm</p>
        </div>
        {result.period_changes.length === 0 ? (
          <div className="trend-empty-state">
            Cần ít nhất hai kỳ có dữ liệu để tính mức thay đổi.
          </div>
        ) : (
          <div className="trend-series-table-wrapper">
            <table className="machine-table trend-series-table">
              <thead>
                <tr>
                  <th>Kỳ</th>
                  <th>Δ Sản lượng</th>
                  <th>Δ Số lỗi</th>
                  <th>Δ Tỷ lệ lỗi</th>
                  <th>Δ Downtime</th>
                  <th>Kỳ trống xen giữa</th>
                </tr>
              </thead>
              <tbody>
                {result.period_changes.map((change) => (
                  <tr key={`change-${change.period_start}`}>
                    <td>{formatPeriod(change.period_start)}</td>
                    <td>
                      {formatTrendValue(change.production_delta)}
                      {change.production_change_percent !== null &&
                        ` (${formatTrendValue(
                          change.production_change_percent,
                          "%"
                        )})`}
                    </td>
                    <td>
                      {formatTrendValue(change.defects_delta)}
                      {change.defects_change_percent !== null &&
                        ` (${formatTrendValue(
                          change.defects_change_percent,
                          "%"
                        )})`}
                    </td>
                    <td>
                      {formatTrendValue(
                        change.defect_rate_delta_percentage_points,
                        " điểm %"
                      )}
                    </td>
                    <td>
                      {formatTrendValue(change.downtime_delta)}
                      {change.downtime_change_percent !== null &&
                        ` (${formatTrendValue(
                          change.downtime_change_percent,
                          "%"
                        )})`}
                    </td>
                    <td>{change.missing_periods_between}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="dashboard-card trend-dimensions-card">
        <div className="dashboard-card-header">
          <div>
            <span>05</span>
            <h3>Xu hướng theo Model, nhà cung cấp và Batch</h3>
          </div>
          <p>
            Hiển thị tối đa 10 nhóm mỗi chiều, xếp theo tổng sản lượng trong
            khoảng đã chọn.
          </p>
        </div>
        <p className="trend-dimension-disclaimer">
          Đây là phân tích mô tả theo nhóm, không xác định nguyên nhân hay
          chứng minh nhóm nào gây ra lỗi.
        </p>
        {dimensionEntries.length === 0 ? (
          <div className="trend-empty-state">
            Dataset không có các cột Model, Supplier hoặc Batch để phân tích.
          </div>
        ) : (
          <div className="trend-dimension-list">
            {dimensionEntries.map(({ dimension, trend }) => (
                <section
                  className="trend-dimension"
                  key={dimension}
                  aria-label={`Xu hướng theo ${dimensionLabels[dimension]}`}
                >
                  <div className="trend-dimension-heading">
                    <h4>{dimensionLabels[dimension]}</h4>
                    <span>
                      {trend.groups_returned} / {trend.group_limit} nhóm
                    </span>
                  </div>
                  {trend.groups_omitted > 0 && (
                    <p className="trend-dimension-omitted">
                      Đã lược {trend.groups_omitted.toLocaleString("vi-VN")}{" "}
                      nhóm có tổng sản lượng thấp hơn khỏi bảng này.
                    </p>
                  )}
                  {trend.groups.length === 0 ? (
                    <div className="trend-empty-state">
                      Không có nhóm hợp lệ trong khoảng thời gian đã chọn.
                    </div>
                  ) : (
                    <div className="trend-series-table-wrapper">
                      <table className="machine-table trend-series-table">
                        <thead>
                          <tr>
                            <th>{dimensionLabels[dimension]}</th>
                            <th>Kỳ</th>
                            <th>Sản lượng</th>
                            <th>Số lỗi</th>
                            <th>Tỷ lệ lỗi</th>
                            <th>Downtime</th>
                            <th>Dòng dùng / tổng</th>
                          </tr>
                        </thead>
                        <tbody>
                          {trend.groups.flatMap((group) =>
                            group.time_series.map((point) => (
                              <tr
                                key={`${dimension}-${group.name}-${point.period_start}`}
                              >
                                <td>
                                  <strong>{group.name}</strong>
                                  <small className="trend-dimension-total">
                                    Tổng sản lượng nhóm:{" "}
                                    {formatTrendValue(group.total_production)}
                                  </small>
                                </td>
                                <td>{formatPeriod(point.period_start)}</td>
                                <td>{formatTrendValue(point.production)}</td>
                                <td>{formatTrendValue(point.defects)}</td>
                                <td>
                                  {formatTrendValue(point.defect_rate, "%")}
                                </td>
                                <td>{formatTrendValue(point.downtime)}</td>
                                <td>
                                  {point.rows_used} / {point.rows_in_period}
                                </td>
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
            ))}
          </div>
        )}
      </section>

      <section className="dashboard-card trend-anomalies-card">
        <div className="dashboard-card-header">
          <div>
            <span>06</span>
            <h3>Cảnh báo biến động</h3>
          </div>
          <p>
            Cảnh báo thống kê để ưu tiên kiểm tra, không phải xác nhận lỗi
            hay nguyên nhân
          </p>
        </div>
        {result.anomalies.length === 0 ? (
          <div className="trend-empty-state">
            Không phát hiện biến động vượt ngưỡng trong các kỳ đã chọn.
          </div>
        ) : (
          <div className="trend-anomaly-list">
            {result.anomalies.map((anomaly, index) => (
              <article
                className="trend-anomaly"
                key={`${anomaly.type}-${anomaly.period_start}-${index}`}
              >
                <span className="trend-anomaly-badge">Đáng chú ý</span>
                <div>
                  <strong>{anomaly.message}</strong>
                  <p>
                    {formatPeriod(anomaly.previous_period_start)} →{" "}
                    {formatPeriod(anomaly.period_start)}
                    {anomaly.observed_change_percent !== undefined &&
                      ` · ${formatTrendValue(
                        anomaly.observed_change_percent,
                        "%"
                      )}`}
                    {anomaly.observed_change_percentage_points !== undefined &&
                      ` · ${formatTrendValue(
                        anomaly.observed_change_percentage_points,
                        " điểm %"
                      )}`}
                  </p>
                </div>
              </article>
            ))}
          </div>
        )}
        <div className="trend-thresholds">
          Ngưỡng: sản lượng giảm ≥{" "}
          {formatTrendValue(
            Number(result.anomaly_thresholds.production_drop_percent),
            "%"
          )}
          {" · "}số lỗi tăng ≥{" "}
          {formatTrendValue(
            Number(result.anomaly_thresholds.defects_increase_percent),
            "%"
          )}
          {" · "}tỷ lệ lỗi tăng ≥{" "}
          {formatTrendValue(
            Number(
              result.anomaly_thresholds
                .defect_rate_increase_percentage_points
            ),
            " điểm %"
          )}
          {" · "}downtime tăng ≥{" "}
          {formatTrendValue(
            Number(result.anomaly_thresholds.downtime_increase_percent),
            "%"
          )}
        </div>
      </section>

      <section
        className={`dashboard-card trend-ai-card ${
          result.ai_status === "unavailable" ? "trend-ai-unavailable" : ""
        }`}
      >
        <div className="dashboard-card-header">
          <div>
            <span>07</span>
            <h3>AI giải thích xu hướng</h3>
          </div>
          <p>
            {result.ai_status === "available"
              ? "Nhận định có trích dẫn bằng chứng Python"
              : "AI hiện không khả dụng"}
          </p>
        </div>
        {result.ai_status === "unavailable" || !ai ? (
          <div className="trend-ai-fallback" role="status">
            <strong>Vẫn giữ nguyên kết quả thống kê Python</strong>
            <p>
              {result.ai_error ??
                "Dịch vụ AI hiện không khả dụng. Vui lòng thử lại sau."}
            </p>
          </div>
        ) : (
          <>
            <div className="trend-ai-summary">
              <span>{ai.title}</span>
              <p>{ai.summary}</p>
              <EvidenceReferences
                evidenceIds={ai.summary_evidence_ids}
                evidence={ai.evidence}
              />
            </div>

            <div className="trend-ai-grid">
              <div className="trend-ai-panel">
                <h4>Diễn giải xu hướng</h4>
                {ai.trend_interpretation.map((item, index) => (
                  <article
                    className="trend-ai-item"
                    key={`${item.metric}-${index}`}
                  >
                    <div>
                      <strong>{trendMetricLabel(item.metric)}</strong>
                      <span className={`trend-direction trend-direction-${item.direction}`}>
                        {trendDirectionLabel(item.direction)}
                      </span>
                    </div>
                    <p>{item.observation}</p>
                    <EvidenceReferences
                      evidenceIds={item.evidence_ids}
                      evidence={ai.evidence}
                    />
                  </article>
                ))}
              </div>

              <div className="trend-ai-panel">
                <h4>Khu vực rủi ro cần ưu tiên</h4>
                {ai.risk_areas.length === 0 ? (
                  <p className="trend-ai-muted">
                    AI không xếp hạng thêm khu vực rủi ro.
                  </p>
                ) : (
                  ai.risk_areas.map((risk, index) => (
                    <article className="trend-ai-item" key={`${risk.area}-${index}`}>
                      <div>
                        <strong>{risk.area.replaceAll("_", " ")}</strong>
                        <span className={`priority-badge priority-${risk.priority}`}>
                          {risk.priority}
                        </span>
                      </div>
                      <p>{risk.reason}</p>
                      <EvidenceReferences
                        evidenceIds={risk.evidence_ids}
                        evidence={ai.evidence}
                      />
                    </article>
                  ))
                )}
              </div>
            </div>

            <div className="trend-ai-panel trend-actions-panel">
              <h4>Đề xuất bước kiểm tra</h4>
              <div className="trend-action-list">
                {ai.recommended_actions.length === 0 ? (
                  <p className="trend-ai-muted">
                    Không có metric bất thường từ Python cần đề xuất hành động.
                  </p>
                ) : (
                  ai.recommended_actions.map((action, index) => (
                    <article
                      className="trend-ai-item"
                      key={`${action.action}-${index}`}
                    >
                      <div>
                        <strong>{action.action}</strong>
                        <span className="priority-badge">
                          {{
                            inspection: "Kiểm tra",
                            investigation: "Điều tra",
                            corrective: "Khắc phục",
                          }[action.action_type]}
                        </span>
                        <span className={`priority-badge priority-${action.priority}`}>
                          {action.priority}
                        </span>
                      </div>
                      <p>{action.purpose}</p>
                      <EvidenceReferences
                        evidenceIds={action.evidence_ids}
                        evidence={ai.evidence}
                      />
                    </article>
                  ))
                )}
              </div>
            </div>

            <div className="trend-limitations">
              <strong>Giới hạn kết luận</strong>
              <ul>
                {ai.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
              <p>
                Tương quan giữa downtime và tỷ lệ lỗi không tự chứng minh quan
                hệ nhân quả. Xác minh thêm bằng nhật ký máy, lịch sản xuất và
                phân bố lỗi theo model hoặc lô.
              </p>
            </div>
          </>
        )}
      </section>
    </section>
  );
}

/* -------------------------------- */
/* KPI Card */
/* -------------------------------- */

function KPICard({
  label,
  value,
  unit,
  description,
}: {
  label: string;
  value: string;
  unit: string;
  description?: string;
}) {
  return (
    <div className="kpi-card">

      <span className="kpi-label">
        {label}
      </span>

      <div className="kpi-value">
        {value}
      </div>

      <span className="kpi-unit">
        {unit}
      </span>

      {description && (
        <p className="kpi-description">
          {description}
        </p>
      )}

    </div>
  );
}



/* -------------------------------- */
/* Data Quality Card */
/* -------------------------------- */

function DataQualityCard({
  dataQuality,
  dataProcessing,
  hasDefectTypeData,
}: {
  dataQuality: DataQuality;
  dataProcessing: DataProcessing;
  hasDefectTypeData: boolean;
}) {
  const score = dataQuality.quality_score;

  const qualityStatuses = {
    good: {
      label: "Tốt",
      className: "quality-good",
    },
    warning: {
      label: "Cần lưu ý",
      className: "quality-review",
    },
    poor: {
      label: "Kém",
      className: "quality-poor",
    },
    not_assessed: {
      label: "Chưa đánh giá",
      className: "quality-review",
    },
  };

  const qualityStatus = qualityStatuses[dataQuality.quality_status];

  const totalIssues =
    (dataQuality.invalid_rows ?? 0) +
    (dataQuality.empty_rows ?? 0);

  const hasProblems =
    totalIssues > 0 ||
    score === null ||
    Object.keys(
      dataQuality.missing_values || {}
    ).length > 0 ||
    Object.keys(
      dataQuality.invalid_values || {}
    ).length > 0 ||
    Object.keys(
      dataQuality.negative_values || {}
    ).length > 0 ||
    (
      dataQuality.missing_columns &&
      dataQuality.missing_columns.length > 0
    );

  const issueMessages: string[] = [];

  Object.entries(
    dataQuality.missing_values || {}
  ).forEach(
    ([field, count]) => {
      issueMessages.push(
        `Thiếu ${count} giá trị ở trường '${field}'.`
      );
    }
  );

  Object.entries(
    dataQuality.invalid_values || {}
  ).forEach(
    ([field, count]) => {
      issueMessages.push(
        `Có ${count} giá trị không hợp lệ ở trường '${field}'.`
      );
    }
  );

  Object.entries(
    dataQuality.negative_values || {}
  ).forEach(
    ([field, count]) => {
      issueMessages.push(
        `Có ${count} giá trị âm ở trường '${field}'.`
      );
    }
  );

  if ((dataQuality.empty_rows ?? 0) > 0) {
    issueMessages.push(
      `Có ${dataQuality.empty_rows} dòng trống.`
    );
  }

  if ((dataQuality.duplicate_rows ?? 0) > 0) {
    issueMessages.push(
      `Có ${dataQuality.duplicate_rows} dòng trùng lặp; các lần xuất hiện trùng sau bản ghi đầu đã được tính trong nhóm dòng không hợp lệ.`
    );
  }

  if (
    dataQuality.missing_columns &&
    dataQuality.missing_columns.length > 0
  ) {
    issueMessages.push(
      `Thiếu cột: ${dataQuality.missing_columns.join(
        ", "
      )}.`
    );
  }
  if (score === null) {
    issueMessages.push(
      "Chưa đánh giá tính đầy đủ, tính hợp lệ và bản ghi trùng của dữ liệu."
    );
  }
  issueMessages.push(...(dataQuality.warnings ?? []));

  return (
    <section
      className={`dashboard-card data-quality-card ${qualityStatus.className}`}
    >

      <div className="dashboard-card-header">

        <div>

          <span>
            02
          </span>

          <h3>
            Data Quality
          </h3>

        </div>

        <p>
          Dataset validation
        </p>

      </div>



      <div className="data-quality-main">

        <div className="quality-score">

          <div className="quality-score-number">
            {score === null
              ? "—"
              : score.toLocaleString("vi-VN", {
                  minimumFractionDigits: 1,
                  maximumFractionDigits: 1,
                })}
          </div>

          <div className="quality-score-total">
            / 100
          </div>

        </div>

        <div className="quality-status">

          <strong>
            {qualityStatus.label}
          </strong>

          <span>
            {score === null
              ? "Chưa chấm điểm chất lượng dữ liệu"
              : hasProblems
              ? "Dựa trên quy tắc kiểm tra chất lượng dữ liệu đầu vào"
              : "Không phát hiện vấn đề theo các quy tắc kiểm tra"}
          </span>

        </div>

      </div>



      <div className="quality-stats">

        <QualityStat
          label="Tổng dòng ban đầu"
          value={dataQuality.total_rows}
        />

        <QualityStat
          label="Đánh giá hợp lệ"
          value={dataQuality.valid_rows}
        />

        <QualityStat
          label="Đánh giá không hợp lệ"
          value={dataQuality.invalid_rows}
        />

        <QualityStat
          label="Dòng trùng (nằm trong không hợp lệ)"
          value={dataQuality.duplicate_rows}
        />

        <QualityStat
          label="Cảnh báo dữ liệu"
          value={dataQuality.warnings?.length ?? 0}
        />

      </div>

      <div className="processing-summary">
        <div className="processing-summary-heading">
          <div>
            <strong>Lọc bản ghi để tính KPI</strong>
            <span>
              Quy trình này độc lập với đánh giá chất lượng dữ liệu ở trên.
            </span>
          </div>
          <span className="processing-kpi-count">
            {dataProcessing.rows_used_for_kpi.toLocaleString("vi-VN")} dùng tính KPI
          </span>
        </div>

        <div className="processing-stats">
          <QualityStat
            label="Sau loại dòng trống/trùng"
            value={dataProcessing.rows_after_deduplication}
          />
          <QualityStat
            label="Được dùng tính KPI"
            value={dataProcessing.rows_used_for_kpi}
          />
          <QualityStat
            label="Bị loại khỏi KPI"
            value={dataProcessing.invalid_metric_rows_excluded}
          />
        </div>

        {dataProcessing.invalid_metric_rows_excluded > 0 && (
          <div className="processing-reasons">
            <span>Lý do theo metric</span>
            <div>
              {Object.entries(
                dataProcessing.invalid_metric_rows_excluded_by_metric || {}
              )
                .filter(([, count]) => count > 0)
                .map(([metric, count]) => (
                  <span className="processing-reason" key={metric}>
                    {metric}: {count.toLocaleString("vi-VN")} dòng
                  </span>
                ))}
            </div>
            <small>
              Một dòng có thể xuất hiện ở nhiều metric nếu có nhiều giá trị không hợp lệ.
            </small>
          </div>
        )}

        <p className="quality-scoring-basis">
          Điểm chất lượng = số dòng hợp lệ / số dòng dữ liệu × 100.
          Dòng trống được loại khỏi mẫu chấm điểm; các lần xuất hiện trùng
          sau bản ghi đầu được tính vào số dòng không hợp lệ.
        </p>

        <p className="quality-optional-field-note">
          {hasDefectTypeData
            ? 'Defect_Type là trường tùy chọn, không ảnh hưởng đến số dòng hợp lệ. Giá trị loại lỗi bị thiếu được gom vào nhóm "Không xác định" trong phân tích loại lỗi.'
            : "Dữ liệu không có cột Defect_Type; trường này không thuộc các điều kiện chấm điểm chất lượng dữ liệu."}
        </p>
        </div>


      {hasProblems && (
        <div className="quality-issues">

          <div className="quality-issues-title">
            Issues detected
          </div>

          <div className="quality-issues-list">

            {issueMessages
              .slice(0, 10)
              .map(
                (message, index) => (
                  <div
                    className="quality-issue"
                    key={`${message}-${index}`}
                  >

                    <span>
                      {String(
                        index + 1
                      ).padStart(2, "0")}
                    </span>

                    <p>
                      {message}
                    </p>

                  </div>
                )
              )}

          </div>

        </div>
      )}

      {!hasProblems && (
        <div className="quality-success">

          <strong>
            Dữ liệu không có lỗi theo các quy tắc đánh giá chất lượng.
          </strong>

          <span>
            {dataQuality.valid_rows} / {dataQuality.data_rows} dòng dữ liệu
            được đánh giá hợp lệ; {dataProcessing.rows_used_for_kpi} dòng
            được sử dụng để tính KPI.
          </span>

        </div>
      )}

    </section>
  );
}



/* -------------------------------- */
/* Quality Stat */
/* -------------------------------- */

function QualityStat({
  label,
  value,
}: {
  label: string;
  value: number | null;
}) {
  return (
    <div className="quality-stat">

      <span>
        {label}
      </span>

      <strong>
        {value === null ? "Chưa đánh giá" : value.toLocaleString("vi-VN")}
      </strong>

    </div>
  );
}



/* -------------------------------- */
/* Performance Table */
/* -------------------------------- */

function PerformanceTable({
  number,
  title,
  subtitle,
  items,
  field,
}: {
  number: string;
  title: string;
  subtitle: string;
  items: PerformanceItem[];
  field:
    | "product"
    | "model"
    | "component"
    | "supplier"
    | "batch";
}) {
  return (
    <section className="dashboard-card">

      <div className="dashboard-card-header">

        <div>

          <span>
            {number}
          </span>

          <h3>
            {title}
          </h3>

        </div>

        <p>
          {subtitle}
        </p>

      </div>



      <div className="machine-table-wrapper">

        <table className="machine-table">

          <thead>

            <tr>

              <th>
                {getFieldLabel(field)}
              </th>

              <th>
                Production
              </th>

              <th>
                Defects
              </th>

              <th>
                Defect rate
              </th>

              <th>
                Downtime
              </th>

            </tr>

          </thead>

          <tbody>

            {items.map(
              (item, index) => (

                <tr
                  key={
                    String(
                      item[field] ??
                      index
                    )
                  }
                >

                  <td>

                    <strong>
                      {String(
                        item[field] ??
                        "N/A"
                      )}
                    </strong>

                  </td>

                  <td>
                    {item.production.toLocaleString(
                      "vi-VN"
                    )}
                  </td>

                  <td>
                    {item.defects.toLocaleString(
                      "vi-VN"
                    )}
                  </td>

                  <td>

                    <span className="rate-value">
                      {item.defect_rate.toFixed(
                        2
                      )}
                      %
                    </span>

                  </td>

                  <td>
                    {item.downtime.toLocaleString(
                      "vi-VN"
                    )}{" "}
                    phút
                  </td>

                </tr>

              )
            )}

          </tbody>

        </table>

      </div>

    </section>
  );
}



/* -------------------------------- */
/* AI Section */
/* -------------------------------- */

function AISection({
  title,
  items,
  className,
}: {
  title: string;
  items: string[];
  className: string;
}) {
  return (
    <section
      className={`dashboard-card ai-card ${className}`}
    >

      <div className="dashboard-card-header">

        <div>
          <h3>
            {title}
          </h3>

        </div>

      </div>



      {items.length === 0 ? (
        <p className="empty-ai">
          Không có dữ liệu.
        </p>
      ) : (
        <div className="ai-list">

          {items.map(
            (item, index) => (

              <div
                className="ai-item"
                key={`${index}-${item}`}
              >
                <p>
                  <AIText>{item}</AIText>
                </p>

              </div>

            )
          )}

        </div>
      )}

    </section>
  );
}



function AIAnalysisSection({
  number,
  title,
  subtitle,
  analysis,
}: {
  number: string;
  title: string;
  subtitle: string;
  analysis: AnalysisSection;
}) {
  return (
    <section className="dashboard-card ai-analysis-card">

      <div className="dashboard-card-header">
        <div>
          <div className="ai-section-title">
            <span>{number}</span>

            <h3>{title}</h3>
          </div>
        </div>

        <p>{subtitle}</p>
      </div>

      <div className="ai-analysis-summary">
        <p>
          <AIText>{analysis.summary}</AIText>
        </p>
      </div>

      {analysis.key_observations.length > 0 && (
        <div className="ai-observations">

          <div className="ai-subsection-title">
            Nhận định chính
          </div>

          <div className="ai-observation-list">

            {analysis.key_observations.map(
              (observation, index) => (
                <div
                  className="ai-observation"
                  key={`${number}-${index}`}
                >
                  <span>
                    {String(index + 1).padStart(2, "0")}
                  </span>

                  <p>
                    <AIText>{observation}</AIText>
                  </p>
                </div>
              )
            )}

          </div>
        </div>
      )}

    </section>
  );
}



function AnomalyHighlightsSection({
  number,
  anomalyAnalysis,
}: {
  number: string;
  anomalyAnalysis: AnomalyAnalysis;
}) {
  const findings = anomalyAnalysis.findings;
  const groupLabels: Record<string, string> = {
    product: "Sản phẩm",
    model: "Model",
    component: "Linh kiện",
    supplier: "Nhà cung cấp",
    batch: "Batch",
  };
  const highlights: {
    key: string;
    title: string;
    description: string;
    type: "ranking" | "rule";
  }[] = [];

  const addGroupFindings = (
    source: Record<string, GroupExtreme> | undefined,
    metric: "defect_rate" | "downtime" | "production"
  ) => {
    Object.entries(source ?? {}).forEach(([group, finding]) => {
      const groupLabel = groupLabels[group] ?? group;
      const value = finding.value.toLocaleString("vi-VN", {
        maximumFractionDigits: 2,
      });
      const title =
        metric === "defect_rate"
          ? `Tỷ lệ lỗi cao nhất · ${groupLabel}`
          : metric === "downtime"
            ? `Downtime cao nhất · ${groupLabel}`
            : `Sản lượng thấp nhất · ${groupLabel}`;
      const description =
        metric === "defect_rate"
          ? `${finding.entity}: ${value}%. Đây là thứ hạng trong dữ liệu, không tự chứng minh nguyên nhân gây lỗi.`
          : metric === "downtime"
            ? `${finding.entity}: ${value} phút. Đây là thứ hạng trong dữ liệu, không tự xác định nguyên nhân downtime.`
            : `${finding.entity}: ${value} đơn vị. Đây là thứ hạng trong dữ liệu.`;

      highlights.push({
        key: `${metric}-${group}-${finding.entity}`,
        title,
        description,
        type: "ranking",
      });
    });
  };

  addGroupFindings(findings.highest_defect_rate, "defect_rate");
  addGroupFindings(findings.highest_downtime, "downtime");
  addGroupFindings(findings.lowest_production, "production");

  const dailyChange = findings.largest_daily_change;
  if (
    dailyChange?.detected &&
    dailyChange.from_date &&
    dailyChange.to_date &&
    dailyChange.previous_production !== undefined &&
    dailyChange.current_production !== undefined
  ) {
    const directionLabel = {
      increase: "tăng",
      decrease: "giảm",
      unchanged: "không đổi",
    }[dailyChange.direction ?? "unchanged"];
    const changeAmount =
      dailyChange.change === undefined
        ? ""
        : ` (${dailyChange.change > 0 ? "+" : ""}${dailyChange.change.toLocaleString("vi-VN")} đơn vị)`;
    highlights.push({
      key: "largest-daily-change",
      title: "Thay đổi sản lượng lớn nhất giữa hai ngày liên tiếp",
      description:
        `Từ ${dailyChange.from_date} đến ${dailyChange.to_date}, sản lượng ${directionLabel} từ ${dailyChange.previous_production.toLocaleString("vi-VN")} đến ${dailyChange.current_production.toLocaleString("vi-VN")} đơn vị${changeAmount}.`,
      type: "ranking",
    });
  }

  const batchFinding = findings.unusual_batch_defect_rate;
  if (batchFinding?.detected) {
    batchFinding.outliers.forEach((outlier) => {
      highlights.push({
        key: `batch-outlier-${outlier.entity}`,
        title: "Batch ngoài ngưỡng IQR",
        description:
          `${outlier.entity}: tỷ lệ lỗi ${outlier.defect_rate.toLocaleString("vi-VN", { maximumFractionDigits: 2 })}%. Đây là phát hiện thống kê, không phải kết luận nguyên nhân.`,
        type: "rule",
      });
    });
  }

  const modelFinding = findings.model_quality_difference;
  if (
    modelFinding?.detected &&
    modelFinding.lowest_model &&
    modelFinding.highest_model &&
    modelFinding.spread_percentage_points !== undefined
  ) {
    highlights.push({
      key: "model-quality-difference",
      title: "Chênh lệch tỷ lệ lỗi giữa các model vượt ngưỡng",
      description:
        `${modelFinding.lowest_model} đến ${modelFinding.highest_model}: chênh ${modelFinding.spread_percentage_points.toLocaleString("vi-VN", { maximumFractionDigits: 2 })} điểm phần trăm.`,
      type: "rule",
    });
  }

  const ruleNotes = [
    ...(dailyChange?.detected === false && dailyChange.reason
      ? [`Biến động theo ngày: ${dailyChange.reason}`]
      : []),
    ...(batchFinding?.detected === false && batchFinding.reason
      ? [`Ngoại lệ batch (IQR): ${batchFinding.reason}`]
      : []),
    ...(modelFinding?.detected === false && modelFinding.reason
      ? [`Chênh lệch model: ${modelFinding.reason}`]
      : []),
  ];

  return (
    <section className="dashboard-card anomaly-highlights-card">
      <div className="dashboard-card-header">
        <div>
          <div className="ai-section-title">
            <span>{number}</span>
            <h3>Phát hiện và thứ hạng đáng chú ý</h3>
          </div>
        </div>
        <p>Python anomaly analysis</p>
      </div>

      <p className="anomaly-guidance">
        Các phát hiện dưới đây được đưa vào để AI cân nhắc khi lập khuyến nghị.
        Không phải mỗi phát hiện đều cần một hành động riêng; thứ hạng cao nhất
        không đồng nghĩa với ngoại lệ thống kê hay nguyên nhân đã được xác nhận.
      </p>

      {anomalyAnalysis.status !== "completed" ? (
        <div className="empty-ai">
          Chưa đủ dữ liệu để hoàn tất phân tích bất thường.
        </div>
      ) : (
        <>
          {highlights.length > 0 ? (
            <div className="anomaly-highlight-list">
              {highlights.map((highlight) => (
                <article
                  className={`anomaly-highlight anomaly-${highlight.type}`}
                  key={highlight.key}
                >
                  <span className="anomaly-highlight-type">
                    {highlight.type === "rule"
                      ? "Phát hiện theo quy tắc"
                      : "Thứ hạng"}
                  </span>
                  <h4>{highlight.title}</h4>
                  <p>{highlight.description}</p>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-ai">
              Không có thứ hạng hoặc phát hiện bất thường đủ dữ liệu để hiển thị.
            </div>
          )}

          {ruleNotes.length > 0 && (
            <div className="anomaly-rule-notes">
              {ruleNotes.map((note) => (
                <p key={note}>{note}</p>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}



function RiskAreasSection({
  number,
  risks,
}: {
  number: string;
  risks: RiskArea[];
}) {
  return (
    <section className="dashboard-card risk-areas-card">

      <div className="dashboard-card-header">

        <div>
          <div className="ai-section-title">
            <span>{number}</span>

            <h3>Khu vực rủi ro</h3>
          </div>
        </div>

        <p>Risk areas</p>

      </div>

      <p className="risk-level-note">
        Backend chuẩn hóa mức rủi ro theo ngưỡng đã cấu hình. Nếu chưa có
        ngưỡng tương ứng, “Trung bình” là mức mặc định trung tính, không
        phải kết luận về mức độ nghiêm trọng.
      </p>

      {risks.length === 0 ? (
        <div className="empty-ai">
          Không phát hiện khu vực rủi ro nổi bật.
        </div>
      ) : (
        <div className="risk-grid">

          {risks.map((risk, index) => (
            <RiskAreaCard
              key={`${risk.entity_type}-${risk.entity_name}-${index}`}
              risk={risk}
            />
          ))}

        </div>
      )}

    </section>
  );
}



function RiskAreaCard({
  risk,
}: {
  risk: RiskArea;
}) {
  const riskLabel = {
    low: "Thấp",
    medium: "Trung bình",
    high: "Cao",
    critical: "Nghiêm trọng",
  }[risk.risk_level];

  const entityTypeLabel = {
    product: "Sản phẩm",
    model: "Model",
    component: "Linh kiện",
    supplier: "Nhà cung cấp",
    batch: "Batch",
    defect_type: "Loại lỗi",
    date: "Ngày",
    data_quality: "Chất lượng dữ liệu",
  }[risk.entity_type];

  return (
    <article className="risk-area-card">

      <div className="risk-area-top">
        <div className="risk-area-identity">
          <span className="risk-entity-type">
            {entityTypeLabel}
          </span>

          <h4>
            <AIText>{risk.entity_name}</AIText>
          </h4>
        </div>

        <span
          className={`risk-level risk-${risk.risk_level}`}
        >
          {riskLabel}
        </span>

      </div>

      <div className="risk-evidence">

        <div className="ai-subsection-title">
          Bằng chứng
        </div>

        <div className="risk-evidence-grid">

          {risk.evidence.production !== undefined && (
            <EvidenceItem
              label="Sản lượng"
              value={risk.evidence.production}
              unit="đơn vị"
            />
          )}

          {risk.evidence.defects !== undefined && (
            <EvidenceItem
              label="Số lỗi"
              value={risk.evidence.defects}
              unit="lỗi"
            />
          )}

          {risk.evidence.defect_rate !== undefined && (
            <EvidenceItem
              label="Tỷ lệ lỗi"
              value={risk.evidence.defect_rate}
              unit="%"
            />
          )}

          {risk.evidence.downtime !== undefined && (
            <EvidenceItem
              label="Downtime"
              value={risk.evidence.downtime}
              unit="phút"
            />
          )}

          {risk.evidence.quality_score !== undefined && (
            <EvidenceItem
              label="Điểm chất lượng dữ liệu"
              value={risk.evidence.quality_score}
              unit="/100"
            />
          )}

        </div>

      </div>

      <div className="risk-observation">

        <div className="ai-subsection-title">
          Nhận định
        </div>

        <p>
          <AIText>{risk.observation}</AIText>
        </p>

      </div>

      {risk.investigation_points.length > 0 && (
        <div className="risk-investigation">

          <div className="ai-subsection-title">
            Cần kiểm tra
          </div>

          <div className="investigation-list">

            {risk.investigation_points.map(
              (point, index) => (
                <div
                  className="investigation-item"
                  key={index}
                >
                  <span>→</span>

                  <p>
                    <AIText>{point}</AIText>
                  </p>
                </div>
              )
            )}

          </div>
        </div>
      )}

    </article>
  );
}



function EvidenceItem({
  label,
  value,
  unit,
}: {
  label: string;
  value: number;
  unit: string;
}) {
  const isNegative = value < 0;

  const formattedValue =
    label === "Tỷ lệ lỗi"
      ? formatAIValue(value, "percent")
      : label === "Điểm chất lượng dữ liệu"
        ? formatAIValue(value, "number")
      : formatAIValue(value, "number");

  return (
    <div
      className={`evidence-item ${
        isNegative ? "evidence-negative" : ""
      }`}
    >

      <span className="evidence-label">
        {label}
      </span>

      <div className="evidence-value-row">
        <strong>{formattedValue}</strong>

        <small>{unit}</small>
      </div>

      {isNegative && (
        <span className="evidence-warning">
          Giá trị bất thường
        </span>
      )}

    </div>
  );
}



function RecommendedActionsSection({
  number,
  actions,
}: {
  number: string;
  actions: RecommendedAction[];
}) {
  return (
    <section className="dashboard-card recommended-actions-card">

      <div className="dashboard-card-header">
        <div>
          <div className="ai-section-title">
            <span>{number}</span>

            <h3>Hành động đề xuất</h3>
          </div>
        </div>

        <p>Recommended actions</p>
      </div>

      <p className="risk-level-note">
        Backend xác định mức ưu tiên theo ngưỡng nghiệp vụ đã cấu hình;
        “Trung bình” là mức mặc định trung tính khi không có ngưỡng phù hợp.
      </p>

      {actions.length === 0 ? (
        <div className="empty-ai">
          Chưa có hành động đề xuất.
        </div>
      ) : (
        <div className="recommended-action-list">
          {actions.map((action, index) => (
            <RecommendedActionCard
              key={`${action.target_name}-${index}`}
              action={action}
              index={index}
            />
          ))}
        </div>
      )}

    </section>
  );
}



function RecommendedActionCard({
  action,
  index,
}: {
  action: RecommendedAction;
  index: number;
}) {
  const priorityLabel = {
    low: "Thấp",
    medium: "Trung bình",
    high: "Cao",
    critical: "Nghiêm trọng",
  }[action.priority];

  return (
    <article className="recommended-action">

      <div className="recommended-action-number">
        {String(index + 1).padStart(2, "0")}
      </div>

      <div className="recommended-action-content">

        <div className="recommended-action-heading">

          <span
            className={`priority-badge priority-${action.priority}`}
          >
            {priorityLabel}
          </span>

          <span className="action-target">
            <AIText>{action.target_name}</AIText>
          </span>

        </div>

        <h4>
          <AIText>{action.action}</AIText>
        </h4>

        <p>
          <AIText>{action.reason}</AIText>
        </p>

      </div>

    </article>
  );
}



/* -------------------------------- */
/* Helpers */
/* -------------------------------- */

function decodeHtmlEntities(value: string) {
  if (!value) {
    return "";
  }

  if (typeof window === "undefined") {
    return value;
  }

  const textarea = document.createElement("textarea");
  textarea.innerHTML = value;

  return textarea.value;
}

function normalizeAIText(value: string) {
  if (!value) {
    return "";
  }

  let text = decodeHtmlEntities(String(value));

  text = text
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n");

  text = text
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();

  return text;
}

const HARDWARE_DOMAIN_LABELS: Record<string, string> = {
  cpu: "Bộ xử lý",
  cpu_processor: "Bộ xử lý",
  gpu: "Đồ họa",
  gpu_graphics: "Đồ họa",
  memory: "Bộ nhớ",
  storage: "Lưu trữ",
  power_thermal: "Nguồn và nhiệt",
  monitoring: "Giám sát",
  monitoring_telemetry: "Dữ liệu cảm biến",
  connectivity: "Kết nối",
  firmware: "Firmware",
  diagnostic: "Chẩn đoán",
  performance: "Hiệu năng",
  production: "Sản xuất",
  quality: "Chất lượng",
  hardware: "Phần cứng",
  ddr5: "DDR5",
  dram: "DRAM",
  system_memory: "Bộ nhớ hệ thống",
  gpu_memory: "Bộ nhớ đồ họa",
};

const HARDWARE_FIELD_LABELS: Record<string, string> = {
  "attributes.hardware.device_label": "Tên thiết bị",
  "attributes.sensor.reading_unit": "Đơn vị đo",
  "attributes.sensor.timestamp": "Thời điểm đo",
  "attributes.sensor_name": "Tên cảm biến",
  "attributes.sensor_value": "Giá trị đo",
  "cpu.core_voltage_reported": "Điện áp lõi CPU",
  "cpu.package_temperature": "Nhiệt độ CPU",
  cpu_temperature: "Nhiệt độ CPU",
  gpu_temperature: "Nhiệt độ GPU",
  "gpu.power_draw": "Công suất GPU",
  "gpu.vram_used": "Bộ nhớ đồ họa đã dùng",
  "memory.frequency": "Xung nhịp bộ nhớ",
  "memory.usage": "Mức sử dụng bộ nhớ",
  "storage.health_percent": "Sức khỏe ổ lưu trữ",
  storage_temperature: "Nhiệt độ ổ lưu trữ",
  "power_thermal.fan_speed": "Tốc độ quạt",
};

const QUALITY_STATUS_LABELS: Record<string, string> = {
  passed: "Đạt",
  issues_detected: "Có mục cần xem lại",
  not_evaluated: "Chưa đánh giá",
  not_assessed: "Chưa đánh giá",
};

function hardwareLabel(value: string): string {
  return (
    HARDWARE_FIELD_LABELS[value] ??
    HARDWARE_DOMAIN_LABELS[value] ??
    value
      .replace(/^attributes\./, "")
      .replace(/[._]/g, " ")
      .replace(/\b\w/g, (letter) => letter.toLocaleUpperCase("vi-VN"))
  );
}

function formatHardwareWarning(value: string): string {
  if (value.startsWith("Phân nhóm dựa trên tên trường hoặc nhãn cảm biến;")) {
    return "Các chỉ số được phân loại theo tên trường và nhãn cảm biến. Giá trị thiếu không được tự suy đoán và các phép đo khác đơn vị không được gộp chung.";
  }
  return value;
}

function unitLabel(unit: string | null | undefined): string {
  if (!unit) return "";
  const labels: Record<string, string> = {
    Cel: "°C",
    degC: "°C",
    "deg C": "°C",
    GiBy: "GiB",
    By: "B",
    "1": "không thứ nguyên",
  };
  return labels[unit] ?? unit;
}

function formatMeasurementValue(measurement: {
  raw_value: string | number | null;
  raw_unit: string | null;
  normalized_value: number | null;
  normalized_unit: string | null;
  unit_dimension: string | null;
}): string {
  const rawNumber = Number(measurement.raw_value);
  const rawValue = Number.isFinite(rawNumber)
    ? rawNumber.toLocaleString("vi-VN", { maximumFractionDigits: 6 })
    : String(measurement.raw_value ?? "—");
  const rawUnit =
    measurement.unit_dimension === "temperature"
      ? "°C"
      : unitLabel(measurement.raw_unit);
  const rawText = [rawValue, rawUnit]
    .filter(Boolean)
    .join(" ");

  if (measurement.normalized_value === null) return rawText;

  let value = measurement.normalized_value;
  let unit = unitLabel(measurement.normalized_unit);
  if (measurement.unit_dimension === "frequency" && unit === "Hz") {
    value /= 1_000_000;
    unit = "MHz";
  } else if (measurement.unit_dimension === "information" && unit === "B") {
    if (value >= 1024 ** 3) {
      value /= 1024 ** 3;
      unit = "GiB";
    } else if (value >= 1024 ** 2) {
      value /= 1024 ** 2;
      unit = "MiB";
    } else if (value >= 1024) {
      value /= 1024;
      unit = "KiB";
    }
  }
  const normalizedText = [
    value.toLocaleString("vi-VN", { maximumFractionDigits: 6 }),
    unit,
  ]
    .filter(Boolean)
    .join(" ");
  return rawText === normalizedText
    ? rawText
    : `${rawText} (chuẩn hóa: ${normalizedText})`;
}

function renderInlineMarkdown(value: string) {
  const cleanValue = value
    .replace(/\[knowledge_id:\s*`?([^`\]]+)`?\]/gi, "Nguồn: $1")
    .replace(/\[([Ee]\d+)\]/g, "$1");
  const parts = cleanValue.split(
    /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*|\[(?:E|e)\d+\]|\[[^\]]+\]\(https?:\/\/[^)]+\))/g
  );
  return parts.map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    const linkMatch = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/);
    if (linkMatch) {
      return (
        <a
          href={linkMatch[2]}
          key={index}
          target="_blank"
          rel="noreferrer"
        >
          {linkMatch[1]}
        </a>
      );
    }
    return <span key={index}>{part.replace(/^\[([Ee]\d+)\]$/, "$1")}</span>;
  });
}

function AIResponseText({ children }: { children: string }) {
  type Block =
    | { type: "paragraph"; text: string }
    | { type: "heading"; text: string; level: number }
    | { type: "list"; ordered: boolean; items: string[] };
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flushParagraph = () => {
    if (paragraph.length) {
      blocks.push({ type: "paragraph", text: paragraph.join(" ") });
      paragraph = [];
    }
  };
  const flushList = () => {
    if (list) {
      blocks.push({ type: "list", ...list });
      list = null;
    }
  };

  for (const rawLine of normalizeAIText(children).split("\n")) {
    const line = rawLine.trim();
    if (!line || /^[-*_]{3,}$/.test(line)) {
      flushParagraph();
      flushList();
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      flushParagraph();
      flushList();
      blocks.push({
        type: "heading",
        level: heading[1].length,
        text: heading[2].replace(/^\d+[.)]\s*/, ""),
      });
      continue;
    }
    const bullet = line.match(/^[-*+]\s+(.+)$/);
    const numbered = line.match(/^\d+[.)]\s+(.+)$/);
    if (bullet || numbered) {
      flushParagraph();
      const ordered = Boolean(numbered);
      if (!list || list.ordered !== ordered) {
        flushList();
        list = { ordered, items: [] };
      }
      list.items.push((bullet?.[1] ?? numbered?.[1] ?? "").trim());
      continue;
    }
    flushList();
    paragraph.push(line);
  }
  flushParagraph();
  flushList();

  return (
    <div className="ai-response-content">
      {blocks.map((block, index) => {
        if (block.type === "heading") {
          return (
            <h3 key={index}>
              {renderInlineMarkdown(block.text)}
            </h3>
          );
        }
        if (block.type === "list") {
          const List = block.ordered ? "ol" : "ul";
          return (
            <List key={index}>
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex}>{renderInlineMarkdown(item)}</li>
              ))}
            </List>
          );
        }
        return <p key={index}>{renderInlineMarkdown(block.text)}</p>;
      })}
    </div>
  );
}

function formatAIValue(
  value: number,
  type: "number" | "percent"
) {
  if (type === "percent") {
    return value.toFixed(2);
  }

  return value.toLocaleString("vi-VN", {
    maximumFractionDigits: 2,
  });
}

function AIText({
  children,
}: {
  children: string;
}) {
  const text = normalizeAIText(children);
  return <>{renderInlineMarkdown(text)}</>;
}

function getFieldLabel(
  field:
    | "product"
    | "model"
    | "component"
    | "supplier"
    | "batch"
) {
  switch (field) {
    case "product":
      return "Product";

    case "model":
      return "Model";

    case "component":
      return "Component";

    case "supplier":
      return "Supplier";

    case "batch":
      return "Batch";

    default:
      return "Item";
  }
}



function formatDate(
  date: string
) {
  const parts =
    date.split("-");

  if (parts.length !== 3) {
    return date;
  }

  return `${parts[2]}/${parts[1]}`;
}
