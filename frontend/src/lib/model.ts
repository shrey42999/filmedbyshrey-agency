export type MyMedia = { id: string; preview_url: string; thumb_url: string; moderation_state: "pending" | "approved" | "rejected"; rejection_reason: string; is_cover: boolean; order: number; kind: string };
export type MyProfile = {
  current_state: number | null; current_city: number | null; current_area: string;
  intro: {state: "processing" | "failed" | "pending" | "approved" | "rejected"; url: string | null} | null;
  public_id: string; status: string; status_label: string; review_message: string; pending_changes: string[]; is_live: boolean;
  display_name: string; gender: string; gender_description: string; home_state: number | null; home_city: number | null; home_area: number | null;
  travel_preference: string; experience_level: string; experience_years: number | null; experience_notes: string; height_cm: number | null;
  measurements: string; show_measurements: boolean; appearance: string; show_appearance: boolean; bio: string; skills: string;
  availability_notes: string; available_from: string | null; legal_name: string; date_of_birth: string | null; age: number | null;
  session_rate: number | null; session_hours: number | null; additional_rates: { unit: string; amount: number }[];
  languages: { id: number; proficiency: string }[]; category_ids: number[]; work_location_ids: number[]; work_locations: { id: number; label: string }[];
  publish_consent: boolean;
  instagram: { handle: string; url: string; followers_reported: number | null; followers_approved: number | null; followers_status: string; followers_checked_at: string | null; update_pending: boolean };
  media: MyMedia[]; badges: { type: string; expires_at: string | null; started_at: string }[]; detail_problems: string[]; submission_problems: string[];
  min_photos: number; max_photos: number; max_photo_mb: number; saved_pending_review?: boolean;
};

export const STATUS_TONE: Record<string, "neutral" | "good" | "warn" | "bad" | "info"> = {
  draft: "neutral", submitted: "info", under_review: "info", approved: "good", changes_requested: "warn", rejected: "bad", hidden: "neutral", suspended: "bad", archived: "neutral",
};

export const STATUS_HELP: Record<string, string> = {
  draft: "Complete your profile and submit it for review when you're ready.",
  submitted: "Thanks! Our team will review your profile.",
  under_review: "Our team is reviewing your profile now.",
  approved: "Your profile is live. Brands can find you and enquire through the agency.",
  changes_requested: "We need a few changes before your profile can go live.",
  rejected: "Your profile wasn't approved. See the note from our team.",
  hidden: "Your profile is hidden from brands.",
  suspended: "Your profile is suspended. Please contact the agency.",
  archived: "This profile is archived.",
};
