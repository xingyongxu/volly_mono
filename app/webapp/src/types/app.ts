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

export interface DeviceLLMConfig {
  provider: string;
  model: string;
  temperature: number;
  max_tokens: number;
}

export interface DeviceTTSConfig {
  provider: string;
  voice_id: string;
  speed: number;
}

export interface DeviceASRConfig {
  provider: string;
  language: string;
}

export interface DeviceMemoryConfig {
  max_turns: number;
  persist_interval_sec: number;
}

export interface DeviceContentFilterConfig {
  enabled: boolean;
  max_response_length: number;
  block_keywords: string[];
}

export interface DeviceLLMRoutingConfig {
  default?: DeviceLLMConfig;
  deep_conversation?: DeviceLLMConfig;
  knowledge_qa?: DeviceLLMConfig | null;
}

export interface DeviceDetail extends DeviceSummary {
  device_name: string;
  system_prompt: string;
  llm_config: DeviceLLMConfig;
  llm_routing: DeviceLLMRoutingConfig | null;
  tts_config: DeviceTTSConfig;
  asr_config: DeviceASRConfig;
  memory_config: DeviceMemoryConfig;
  content_filter: DeviceContentFilterConfig;
  tts_provider: string;
  asr_provider: string;
  memory_max_turns: number;
  content_filter_enabled: boolean;
  system_prompt_preview: string;
  accessible_actions: string[];
}

export interface DeviceConfigUpdateInput {
  device_name?: string;
  system_prompt?: string;
  group?: string;
  llm_config?: Partial<DeviceLLMConfig>;
  tts_config?: Partial<DeviceTTSConfig>;
  asr_config?: Partial<DeviceASRConfig>;
  memory_config?: Partial<DeviceMemoryConfig>;
  content_filter?: Partial<DeviceContentFilterConfig>;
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
