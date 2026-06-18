export type UserRole = 'admin' | 'user';
export type DeviceScope = 'all' | 'owned';

export interface UserProfile {
  user_id: string;
  username: string;
  display_name: string;
  role: UserRole;
  device_scope: DeviceScope;
  wechat_openid_bound: boolean;
  owned_device_count: number;
}

export interface LoginResult {
  access_token: string;
  user: UserProfile;
  source: 'api' | 'mock';
}

export interface DeviceSummary {
  device_id: string;
  group: string;
  owner_user_id: string | null;
  owner_display_name: string | null;
  llm_provider: string;
  has_routing: boolean;
  online: boolean;
}

export interface DeviceDetail extends DeviceSummary {
  tts_provider: string;
  asr_provider: string;
  memory_max_turns: number;
  content_filter_enabled: boolean;
  system_prompt_preview: string;
  accessible_actions: string[];
}

export interface MotionKeyframe {
  channel: number;
  angle: number;
  duration_ms: number;
  easing?: string;
}

export interface MotionItem {
  id: number;
  name: string;
  description: string;
  keyframes: MotionKeyframe[];
  bound_device_ids: string[];
  total_bound_devices: number;
  created_at?: number;
  updated_at?: number;
}

export interface DashboardPayload {
  profile: UserProfile;
  role: UserRole;
  stats: {
    visible_device_total: number;
    owned_device_total: number;
    online_device_total: number;
    motion_total: number;
    connected_motion_total: number;
  };
  recent_devices: DeviceSummary[];
  quick_actions: Array<{
    title: string;
    page: string;
  }>;
  capability_hints: string[];
}

export interface UserListResponseItem extends UserProfile {}

export interface MotionSaveInput {
  name: string;
  description: string;
  keyframes: MotionKeyframe[];
  device_ids: string[];
}
