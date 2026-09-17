export type User = {
  id: string;
  email: string;
  full_name: string;
  role: "ADMIN" | "OPERATOR" | "MANAGER" | "PARTICIPANT";
  active: boolean;
};
export type Meeting = {
  id: string;
  title: string;
  description: string;
  meeting_date: string;
  created_by: string;
  status: string;
  protocol_status: string;
  processing_status: string;
  duration: number | null;
  language: string | null;
  demo: boolean;
  retention_until: string | null;
  creator_name?: string;
  participant_count?: number;
  action_item_count?: number;
  completed_count?: number;
  can_edit?: boolean;
  media?: {
    id: string;
    mime: string;
    original_name: string;
    playback_available: boolean;
    playback_mime: string | null;
    size: number;
    duration: number;
  } | null;
};
export type Participant = {
  id: string;
  full_name: string;
  position: string | null;
  organization: string | null;
  user_id: string | null;
  speaker_id: string | null;
};
export type Segment = {
  id: string;
  text: string;
  raw_text: string;
  speaker_id: string | null;
  speaker_name: string | null;
  start_time: number;
  end_time: number;
  edited_at: string | null;
};
export type Evidence = { evidence_segment_ids: string[] };
export type Agenda = Evidence & { title: string; summary: string };
export type Decision = Evidence & {
  text: string;
  confidence: number;
  requires_review: boolean;
};
export type Action = Evidence & {
  id?: string;
  description: string;
  assignee_name: string | null;
  participant_id: string | null;
  deadline: string | null;
  status: string;
  confidence: number;
  requires_review: boolean;
  meeting_id?: string;
  meeting_title?: string;
  display_status?: string;
};
export type Protocol = {
  origin: string;
  id: string;
  version: number;
  status: string;
  human_edited: boolean;
  discussion_summary: string;
  final_summary: string;
  warnings: string[];
  agenda_items: Agenda[];
  decisions: Decision[];
  action_items: Action[];
  approved_at: string | null;
  approved_by: string | null;
  review_note: string | null;
};
export type Page<T> = { items: T[]; total: number };
export type Job = {
  id?: string;
  state: string;
  stage: string;
  progress: number;
  error?: string | null;
  warnings: string[];
};
