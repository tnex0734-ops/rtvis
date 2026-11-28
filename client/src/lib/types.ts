// Types mirror backend/app/schemas.py and actual API responses.

export type Role = "admin" | "operator" | "viewer";
export type AuthorizationStatus = "pending" | "authorized" | "revoked";
export type SourceType = "webcam" | "rtsp" | "upload" | "browser" | "demo";
export type ReviewStatus = "unreviewed" | "verified" | "rejected";
export type SourceMode = "live" | "demo";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface User {
  id: string;
  username: string;
  display_name: string | null;
  role: Role;
  is_active: boolean;
  is_demo: boolean;
  created_at: string;
  last_login_at: string | null;
}


export interface DemoAccessRole {
  role: Role;
  username: string;
  label: string;
  description: string;
}

export interface DemoAccessInfo {
  enabled: boolean;
  roles: DemoAccessRole[];
}

export interface LoginResponse {
  token: string;
  expires_at: string;
  user: User;
}

export interface Person {
  id: string;
  full_name: string;
  roll_number: string;
  department: string | null;
  email: string | null;
  notes: string | null;
  authorization_status: AuthorizationStatus;
  notice_provided: boolean;
  consent_reference: string | null;
  consent_recorded_at: string | null;
  is_active: boolean;
  is_synthetic: boolean;
  created_at: string;
  updated_at: string;
  enrollment_count: number;
  enrollment_status: string;
  sighting_count: number;
  last_seen_at: string | null;
  last_seen_camera: string | null;
}

export interface Enrollment {
  id: string;
  model_name: string;
  quality_score: number | null;
  det_score: number | null;
  face_width: number | null;
  brightness: number | null;
  sharpness: number | null;
  enrolled_at: string;
  revoked_at: string | null;
}

export interface EnrollmentImageResult {
  filename: string;
  accepted: boolean;
  reason: string | null;
  quality_score: number | null;
  det_score: number | null;
  face_width: number | null;
  brightness: number | null;
  sharpness: number | null;
  enrollment_id: string | null;
}

export interface EnrollmentResponse {
  person_id: string;
  accepted: number;
  rejected: number;
  results: EnrollmentImageResult[];
}

export interface CameraRuntime {
  running: boolean;
  state: string;
  fps: number | null;
  latency_ms: number | null;
  frames_processed: number;
  active_tracks: number;
  mode: SourceMode | null;
  started_at: string | null;
  message: string | null;
  counts?: Record<string, number>;
  progress?: VideoProgress | null;
  weapon?: WeaponStageSnapshot | null;
}

export interface VideoProgress {
  position_seconds: number | null;
  duration_seconds: number | null;
  percent: number | null;
  looping: boolean;
}

export interface WeaponStageSnapshot {
  state: "idle" | "ready" | "reduced" | "unavailable" | "disabled" | "demo" | string;
  message: string | null;
  frames_analysed: number;
  frames_dropped: number;
  alerts: number;
  last_inference_ms: number | null;
}

export interface Camera {
  id: string;
  camera_code: string;
  name: string;
  location_label: string | null;
  source_type: SourceType;
  source_display: string | null;
  enabled: boolean;
  loop_video: boolean;
  status: string;
  last_error: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  last_seen_at: string | null;
  has_video: boolean;
  runtime: CameraRuntime;
}

export interface CameraTestResult {
  ok: boolean;
  message: string;
  width: number | null;
  height: number | null;
  fps: number | null;
  elapsed_ms: number;
}

export interface PersonRef {
  id: string;
  full_name: string;
  roll_number: string;
  department: string | null;
  is_synthetic: boolean;
}

export interface CameraRef {
  id: string;
  camera_code: string;
  name: string;
  location_label: string | null;
  is_demo: boolean;
}

export interface DetectionEvent {
  id: string;
  camera_id: string;
  camera: CameraRef | null;
  event_time: string;
  event_type: string;
  track_id: string | null;
  tracking_session_id: string | null;
  sighting_id: string | null;
  detection_class: string | null;
  detection_confidence: number | null;
  person_id: string | null;
  person: PersonRef | null;
  face_match_confidence: number | null;
  bbox: number[] | null;
  source_mode: SourceMode;
  has_evidence: boolean;
  metadata: Record<string, unknown> | null;
  human_review_status: ReviewStatus;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
}

export interface FaceRecord {
  id: string;
  result: string;
  similarity: number | null;
  threshold: number;
  model_name: string;
  face_det_score: number | null;
  face_width: number | null;
  brightness: number | null;
  enhanced: boolean;
  created_at: string;
}

export interface TrackingSessionInfo {
  id: string;
  track_key: string;
  object_class: string;
  first_seen_at: string;
  last_seen_at: string;
  ended_at: string | null;
  frames_seen: number;
  max_confidence: number | null;
  identity_confidence: number | null;
  identity_matched_at: string | null;
  status: string;
}

export interface EventDetail extends DetectionEvent {
  related_events: DetectionEvent[];
  face_records: FaceRecord[];
  tracking_session: TrackingSessionInfo | null;
}

export interface Sighting {
  id: string;
  person_id: string | null;
  person: PersonRef | null;
  camera_id: string;
  camera: CameraRef | null;
  track_key: string;
  identity_status: string;
  first_seen_at: string;
  last_seen_at: string;
  exited_at: string | null;
  duration_seconds: number | null;
  detection_confidence: number | null;
  face_match_confidence: number | null;
  matched_at: string | null;
  source_mode: SourceMode;
  has_evidence: boolean;
  human_review_status: ReviewStatus;
  reviewed_at: string | null;
  review_note: string | null;
}

export interface TimelineStep {
  camera_id: string;
  camera_code: string;
  camera_name: string;
  location_label: string | null;
  first_seen_at: string;
  last_seen_at: string;
  sightings: number;
}

export interface Timeline {
  person: Person;
  sightings: Sighting[];
  camera_sequence: TimelineStep[];
  per_camera: { camera_code: string; count: number }[];
  per_day: { date: string; count: number }[];
  total: number;
  notice: string;
}

export interface EventCounts {
  face_recognized?: number;
  face_unknown?: number;
  object_detected?: number;
  track_entered?: number;
  track_exited?: number;
  weapon_detected?: number;
}

export interface Dashboard {
  generated_at: string;
  window_hours: number;
  people: { total: number; authorized: number };
  cameras: { total: number; enabled: number };
  events_total: number;
  window: {
    sightings: number;
    distinct_people: number;
    counts: { all: EventCounts; live: EventCounts; demo: EventCounts };
    object_classes: Record<string, number>;
    weapon_classes?: Record<string, number>;
    weapon_review?: Record<string, number>;
  };
  weapon_alerts?: { window: number; unreviewed: number; unreviewed_all_time: number; recent: DetectionEvent[] };
  series: { hour: string; persons: number; recognized: number; unknown: number; objects: number; weapons?: number }[];
  per_camera: { camera_id: string; camera_code: string; count: number }[];
  recent_sightings: Sighting[];
  recent_audit: {
    id: string;
    action: string;
    actor_username: string | null;
    target_type: string | null;
    target_id: string | null;
    created_at: string;
  }[];
}

export interface ReportSummary {
  sightings: number;
  recognized_sightings: number;
  unknown_sightings: number;
  events: number;
  object_detections: Record<string, number>;
  weapon_alerts?: { total: number; by_class: Record<string, number>; confirmed: number; false_alarm: number; unreviewed: number };
  per_camera: Record<string, number>;
  per_person: { name: string; roll_number: string; sightings: number }[];
  similarity: { min: number | null; max: number | null; mean: number | null };
  verified: number;
  rejected: number;
  contains_demo_data: boolean;
  contains_live_data: boolean;
  first_record: string | null;
  last_record: string | null;
}

export interface Report {
  id: string;
  title: string;
  created_at: string;
  created_by_username: string | null;
  record_count: number;
  status: string;
  filters: {
    start: string;
    end: string;
    person_id: string | null;
    person_label: string | null;
    camera_ids: string[];
    include_objects: boolean;
    include_weapons?: boolean;
    include_unknown: boolean;
    source_mode: "all" | "live" | "demo";
  };
  summary: ReportSummary | null;
}

export interface SettingSchema {
  key: string;
  label: string;
  description: string;
  type: "float" | "int" | "bool" | "list" | "weapon_list";
  value: unknown;
  minimum?: number | null;
  maximum?: number | null;
  options?: WeaponClassOption[];
}

export interface WeaponClassOption {
  key: string;
  label: string;
  family: "bladed" | "firearm" | "generic" | "tool" | string;
  default_enabled: boolean;
}

export type SettingsValues = Record<string, unknown> & {
  recognition_threshold: number;
  processing_enabled: boolean;
  retention_days: number;
  object_classes: string[];
};

export interface SettingsResponse {
  values: SettingsValues;
  schema: SettingSchema[];
  changed?: string[];
}

export interface VisionStatus {
  vision_enabled: boolean;
  detector: { model: string; weights_present: boolean; state: string; error: string | null; tracker: string; device?: string };
  face: {
    model: string;
    weights_present: boolean;
    state: string;
    error: string | null;
    runtime: string;
    templates_loaded: number;
    templates_loaded_at: number | null;
  };
  weapon?: WeaponModelStatus;
  checked_at: number;
}

export interface WeaponModelStatus {
  enabled_by_environment: boolean;
  model: string;
  source: "oiv7" | "coco" | string;
  dataset: string;
  primary_model: string;
  primary_weights_present: boolean;
  state: string;
  error: string | null;
  coverage: string[];
  not_covered: string[];
  reduced_coverage: boolean;
  input_size: number;
  device: string;
  frames_analysed?: number;
  last_inference_ms?: number | null;
  alerts_raised?: number;
}

export interface WeaponSummary {
  enabled: boolean;
  unreviewed: number;
  latest: DetectionEvent[];
  model: Pick<WeaponModelStatus, "model" | "source" | "state" | "reduced_coverage" | "coverage" | "not_covered" | "primary_weights_present">;
}

export interface PhotoBox {
  bbox: [number, number, number, number];
  confidence?: number;
}

export interface PhotoAnalysis {
  width: number;
  height: number;
  weapons: (PhotoBox & { class: string; label: string; family: string; confidence: number; below_threshold: boolean })[];
  objects: (PhotoBox & { class: string; confidence: number })[];
  faces: {
    bbox: [number, number, number, number];
    det_score: number;
    face_width: number;
    matched: boolean;
    result: "matched" | "unknown" | "face_too_small" | string;
    similarity?: number | null;
    person_id?: string | null;
    full_name?: string | null;
    roll_number?: string | null;
  }[];
  models: Record<string, string>;
  timings_ms: Record<string, number>;
  errors: Record<string, string>;
  weapon_threshold: number;
  recognition_threshold: number;
  weapon_coverage?: string[];
  templates_loaded?: number;
  advisory: string;
  note: string;
  summary: { weapon_alerts: number; weapon_low_confidence: number; people: number; objects: number; faces: number; recognized: number };
}

export interface VideoAnalysisItem extends Camera {
  counts: Record<string, number>;
}

export interface VideoResults {
  camera: Camera;
  counts: Record<string, number>;
  people_tracked: number;
  unidentified_people: number;
  recognized_people: {
    person_id: string;
    full_name: string;
    roll_number: string;
    is_synthetic: boolean;
    sightings: number;
    first_seen_at: string | null;
    best_match: number | null;
  }[];
  objects: { class: string; count: number }[];
  weapon_alerts: DetectionEvent[];
}

export interface SampleItem {
  key: string;
  kind: "video" | "face" | "weapon";
  title: string;
  description: string;
  expected?: string;
  credit: string;
  license: string;
  filename: string;
  available: boolean;
  bytes: number | null;
}

export interface SystemStatus {
  app: string;
  environment: string;
  demo_mode_available: boolean;
  database: string;
  database_version?: string | null;
  /** Fastest of three SELECT 1 round trips, in milliseconds. */
  database_latency_ms?: number | null;
  processing_enabled: boolean;
  running_cameras: { camera_id: string; camera_code: string; mode: SourceMode; state: string; fps: number | null; latency_ms: number | null }[];
  live_workers: number;
  demo_workers: number;
  websocket_clients: number;
  vision: VisionStatus;
  time: string;
}

export interface AuditEntry {
  id: string;
  actor_username: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  metadata: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export interface LogEntry {
  time: string;
  level: string;
  logger: string;
  message: string;
}

// ---------------------------------------------------------------- live stream

export interface OverlayDetection {
  class: string;
  confidence: number;
  bbox: [number, number, number, number];
  track_id: string | null;
  track_number: number | null;
  confirmed: boolean;
  identity?: { person_id: string; name: string; roll_number: string; similarity: number };
  identity_status?: "matched" | "unknown" | "no_face" | "pending";
  face_bbox?: [number, number, number, number];
  /** Present on weapon-class boxes. These are objects only; never linked to a person. */
  kind?: "weapon";
  label?: string;
  family?: string;
  alerted?: boolean;
  hits?: number;
}

export interface FrameMeta {
  type: "frame";
  seq: number;
  camera_id: string;
  camera_code: string;
  mode: SourceMode;
  timestamp: string;
  width: number;
  height: number;
  fps: number | null;
  latency_ms: number | null;
  frames_processed: number;
  active_tracks: number;
  threshold: number;
  detections: OverlayDetection[];
  weapon?: { state: string; alerts: number };
  progress?: VideoProgress | null;
}

export type BusMessage =
  | { type: "hello"; user: string }
  | { type: "ping" }
  | { type: "event"; data: DetectionEvent }
  | { type: "camera_status"; camera_id: string; data: CameraRuntime }
  | { type: "settings"; data: SettingsValues }
  | { type: "weapon_alert"; data: DetectionEvent };
