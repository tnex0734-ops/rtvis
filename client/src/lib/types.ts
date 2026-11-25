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
  };
  series: { hour: string; persons: number; recognized: number; unknown: number; objects: number }[];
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
    include_unknown: boolean;
    source_mode: "all" | "live" | "demo";
  };
  summary: ReportSummary | null;
}

export interface SettingSchema {
  key: string;
  label: string;
  description: string;
  type: "float" | "int" | "bool" | "list";
  value: unknown;
  minimum?: number | null;
  maximum?: number | null;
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
  checked_at: number;
}

export interface SystemStatus {
  app: string;
  environment: string;
  demo_mode_available: boolean;
  database: string;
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
}

export type BusMessage =
  | { type: "hello"; user: string }
  | { type: "ping" }
  | { type: "event"; data: DetectionEvent }
  | { type: "camera_status"; camera_id: string; data: CameraRuntime }
  | { type: "settings"; data: SettingsValues };
