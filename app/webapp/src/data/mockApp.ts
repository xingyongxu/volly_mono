import type {
  DashboardPayload,
  DeviceConfigUpdateInput,
  DeviceDetail,
  DeviceSummary,
  LoginResult,
  MotionItem,
  MotionKeyframe,
  MotionSaveInput,
  UserProfile,
  UserRole,
} from '../types/app';

interface MockSession {
  access_token: string;
  user_id: string;
}

const users: UserProfile[] = [
  {
    user_id: 'admin_001',
    username: 'admin',
    display_name: '超级管理员',
    role: 'admin',
    device_scope: 'all',
    wechat_openid_bound: false,
    owned_device_count: 0,
  },
  {
    user_id: 'user_001',
    username: 'user_demo',
    display_name: '普通用户演示账号',
    role: 'user',
    device_scope: 'owned',
    wechat_openid_bound: false,
    owned_device_count: 2,
  },
];

let devices: DeviceSummary[] = [
  { device_id: 'teddy_001', group: 'stable', owner_user_id: 'user_001', owner_display_name: '普通用户演示账号', llm_provider: 'volcengine', has_routing: true, online: true },
  { device_id: 'teddy_002', group: 'beta', owner_user_id: null, owner_display_name: null, llm_provider: 'volcengine', has_routing: false, online: false },
  { device_id: 'teddy_003', group: 'stable', owner_user_id: 'user_001', owner_display_name: '普通用户演示账号', llm_provider: 'mock', has_routing: false, online: true },
  { device_id: 'teddy_004', group: 'canary', owner_user_id: null, owner_display_name: null, llm_provider: 'ernie', has_routing: true, online: false },
  { device_id: 'teddy_005', group: 'stable', owner_user_id: null, owner_display_name: null, llm_provider: 'spark', has_routing: false, online: false },
];

let deviceDetails: DeviceDetail[] = [
  {
    ...devices[0],
    device_name: '灵动熊 Teddy 001',
    system_prompt: '你是灵动芯界设备上的语音角色，回答要简洁、友好、有一点陪伴感。',
    llm_config: { provider: 'volcengine', model: 'ep-smart', temperature: 0.7, max_tokens: 512 },
    llm_routing: {
      default: { provider: 'volcengine', model: 'ep-smart', temperature: 0.7, max_tokens: 512 },
      deep_conversation: { provider: 'volcengine', model: 'ep-deep', temperature: 0.9, max_tokens: 1024 },
    },
    tts_config: { provider: 'volcengine', voice_id: 'zh_female_cancan_mars_bigtts', speed: 1 },
    asr_config: { provider: 'volcengine', language: 'zh' },
    memory_config: { max_turns: 20, persist_interval_sec: 300 },
    content_filter: { enabled: true, max_response_length: 200, block_keywords: ['危险', '爆炸'] },
    tts_provider: 'volcengine',
    asr_provider: 'volcengine',
    memory_max_turns: 20,
    content_filter_enabled: true,
    system_prompt_preview: '你是灵动芯界设备上的语音角色，回答要简洁、友好、有一点陪伴感。',
    accessible_actions: ['update_config', 'rotate_token', 'update_owner', 'view_motions'],
  },
  {
    ...devices[1],
    device_name: '灵动熊 Teddy 002',
    system_prompt: '你是 beta 分组设备，适合测试新能力。',
    llm_config: { provider: 'volcengine', model: 'ep-beta', temperature: 0.8, max_tokens: 600 },
    llm_routing: null,
    tts_config: { provider: 'volcengine', voice_id: 'zh_male_haoran', speed: 1.05 },
    asr_config: { provider: 'volcengine', language: 'zh' },
    memory_config: { max_turns: 16, persist_interval_sec: 300 },
    content_filter: { enabled: true, max_response_length: 180, block_keywords: [] },
    tts_provider: 'volcengine',
    asr_provider: 'volcengine',
    memory_max_turns: 16,
    content_filter_enabled: true,
    system_prompt_preview: '你是 beta 分组设备，适合测试新能力。',
    accessible_actions: ['update_config', 'rotate_token', 'update_owner', 'view_motions'],
  },
  {
    ...devices[2],
    device_name: '灵动熊 Teddy 003',
    system_prompt: '你面向普通用户演示，回答更生活化。',
    llm_config: { provider: 'mock', model: 'mock-friendly', temperature: 0.65, max_tokens: 480 },
    llm_routing: null,
    tts_config: { provider: 'volcengine', voice_id: 'zh_female_shuangkuaisisi_moon_bigtts', speed: 1 },
    asr_config: { provider: 'volcengine', language: 'zh' },
    memory_config: { max_turns: 12, persist_interval_sec: 300 },
    content_filter: { enabled: true, max_response_length: 160, block_keywords: ['辱骂'] },
    tts_provider: 'volcengine',
    asr_provider: 'volcengine',
    memory_max_turns: 12,
    content_filter_enabled: true,
    system_prompt_preview: '你面向普通用户演示，回答更生活化。',
    accessible_actions: ['view_motions'],
  },
  {
    ...devices[3],
    device_name: '灵动熊 Teddy 004',
    system_prompt: '你是 canary 试验设备。',
    llm_config: { provider: 'ernie', model: 'ernie-lite', temperature: 0.75, max_tokens: 512 },
    llm_routing: {
      default: { provider: 'ernie', model: 'ernie-lite', temperature: 0.75, max_tokens: 512 },
      deep_conversation: { provider: 'ernie', model: 'ernie-pro', temperature: 0.85, max_tokens: 768 },
    },
    tts_config: { provider: 'xfyun', voice_id: 'xiaoyan', speed: 1 },
    asr_config: { provider: 'xfyun', language: 'zh' },
    memory_config: { max_turns: 18, persist_interval_sec: 240 },
    content_filter: { enabled: false, max_response_length: 220, block_keywords: [] },
    tts_provider: 'xfyun',
    asr_provider: 'xfyun',
    memory_max_turns: 18,
    content_filter_enabled: false,
    system_prompt_preview: '你是 canary 试验设备。',
    accessible_actions: ['update_config', 'rotate_token', 'update_owner', 'view_motions'],
  },
  {
    ...devices[4],
    device_name: '灵动熊 Teddy 005',
    system_prompt: '你是稳定版演示设备。',
    llm_config: { provider: 'spark', model: 'spark-lite', temperature: 0.68, max_tokens: 512 },
    llm_routing: null,
    tts_config: { provider: 'baidu', voice_id: '4100', speed: 1 },
    asr_config: { provider: 'xfyun', language: 'zh' },
    memory_config: { max_turns: 14, persist_interval_sec: 300 },
    content_filter: { enabled: true, max_response_length: 180, block_keywords: ['隐私'] },
    tts_provider: 'baidu',
    asr_provider: 'xfyun',
    memory_max_turns: 14,
    content_filter_enabled: true,
    system_prompt_preview: '你是稳定版演示设备。',
    accessible_actions: ['update_config', 'rotate_token', 'update_owner', 'view_motions'],
  },
];

const defaultKeyframes: MotionKeyframe[] = [
  { channel: 1, angle: 30, duration_ms: 300, easing: 'ease-in' },
  { channel: 1, angle: 90, duration_ms: 500, easing: 'ease-out' },
];

let motions: MotionItem[] = [
  { id: 1, name: 'hello_wave', description: '抬手打招呼', keyframes: defaultKeyframes, bound_device_ids: ['teddy_001', 'teddy_002'], total_bound_devices: 2 },
  { id: 2, name: 'happy_nod', description: '轻快点头', keyframes: defaultKeyframes, bound_device_ids: ['teddy_003'], total_bound_devices: 1 },
  { id: 3, name: 'sleep_mode', description: '进入休眠姿态', keyframes: defaultKeyframes, bound_device_ids: ['teddy_001'], total_bound_devices: 1 },
];

const sessions = new Map<string, MockSession>();
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

const findUserById = (userId: string) => users.find((item) => item.user_id === userId) || null;
const findUserByToken = (token: string) => {
  const session = sessions.get(token);
  if (session) {
    return findUserById(session.user_id);
  }
  if (token.startsWith('mock-')) {
    return findUserById(token.replace('mock-', ''));
  }
  return null;
};

const hydrateUserOwnership = () => {
  users.forEach((user) => {
    user.owned_device_count = devices.filter((device) => device.owner_user_id === user.user_id).length;
  });
};

const visibleDevices = (role: UserRole, userId: string) =>
  role === 'admin' ? devices : devices.filter((device) => device.owner_user_id === userId);

const visibleDeviceDetails = (role: UserRole, userId: string) =>
  role === 'admin' ? deviceDetails : deviceDetails.filter((device) => device.owner_user_id === userId);

const getAccessibleActions = (role: UserRole) =>
  role === 'admin' ? ['update_config', 'rotate_token', 'update_owner', 'view_motions'] : ['view_motions'];

const syncDeviceSummaries = () => {
  devices = deviceDetails.map((detail) => ({
    device_id: detail.device_id,
    group: detail.group,
    owner_user_id: detail.owner_user_id,
    owner_display_name: detail.owner_display_name,
    llm_provider: detail.llm_config.provider,
    has_routing: detail.llm_routing !== null,
    online: detail.online,
  }));
  hydrateUserOwnership();
};

const refreshDerivedFields = (detail: DeviceDetail, role: UserRole): DeviceDetail => ({
  ...detail,
  llm_provider: detail.llm_config.provider,
  has_routing: detail.llm_routing !== null,
  tts_provider: detail.tts_config.provider,
  asr_provider: detail.asr_config.provider,
  memory_max_turns: detail.memory_config.max_turns,
  content_filter_enabled: detail.content_filter.enabled,
  system_prompt_preview: detail.system_prompt.slice(0, 120),
  accessible_actions: getAccessibleActions(role),
});

const visibleMotions = (role: UserRole, userId: string) => {
  const allowedDeviceIds = new Set(visibleDevices(role, userId).map((device) => device.device_id));
  return role === 'admin'
    ? motions
    : motions.filter((motion) => motion.bound_device_ids.some((deviceId) => allowedDeviceIds.has(deviceId)));
};

export const demoAccounts = [
  { role: '管理员', username: 'admin', password: 'admin123' },
  { role: '普通用户', username: 'user_demo', password: 'user123' },
];

export const mockLogin = async (username: string, password: string): Promise<LoginResult> => {
  const accepted = (username === 'admin' && password === 'admin123') || (username === 'user_demo' && password === 'user123');
  if (!accepted) {
    throw new Error('账号或密码不正确');
  }
  const user = users.find((item) => item.username === username);
  if (!user) {
    throw new Error('账号或密码不正确');
  }
  const accessToken = `mock-${user.user_id}`;
  sessions.set(accessToken, { access_token: accessToken, user_id: user.user_id });
  return { access_token: accessToken, user: clone(user), source: 'mock' };
};

export const mockCurrentUser = async (token: string): Promise<UserProfile> => {
  const user = findUserByToken(token);
  if (!user) {
    throw new Error('Mock session expired');
  }
  hydrateUserOwnership();
  return clone(user);
};

export const mockLogout = async (token: string) => {
  sessions.delete(token);
  return { ok: true };
};

export const mockDashboard = async (token: string): Promise<DashboardPayload> => {
  const user = await mockCurrentUser(token);
  const currentDevices = visibleDevices(user.role, user.user_id);
  const currentMotions = visibleMotions(user.role, user.user_id);
  return {
    profile: user,
    role: user.role,
    stats: {
      visible_device_total: currentDevices.length,
      owned_device_total: devices.filter((item) => item.owner_user_id === user.user_id).length,
      online_device_total: currentDevices.filter((item) => item.online).length,
      motion_total: currentMotions.length,
      connected_motion_total: currentMotions.filter((item) => item.bound_device_ids.length > 0).length,
    },
    recent_devices: clone(currentDevices.slice(0, 4)),
    quick_actions: [
      { title: '设备总览', page: 'devices' },
      { title: '动作编排', page: 'motions' },
      { title: '账号权限', page: 'account' },
    ],
    capability_hints: user.role === 'admin'
      ? ['可查看全部设备', '可编辑 motions 并同步到在线设备', '已预留普通用户设备归属权限']
      : ['当前仅能查看名下设备', '设备归属来自 owner_user_id', '可继续扩展微信 openid 登录'],
  };
};

export const mockUsers = async (): Promise<UserProfile[]> => {
  hydrateUserOwnership();
  return clone(users);
};

export const mockDevices = async (token: string): Promise<DeviceSummary[]> => {
  const user = await mockCurrentUser(token);
  syncDeviceSummaries();
  hydrateUserOwnership();
  return clone(visibleDevices(user.role, user.user_id));
};

export const mockDeviceDetail = async (token: string, deviceId: string): Promise<DeviceDetail> => {
  const user = await mockCurrentUser(token);
  const current = visibleDeviceDetails(user.role, user.user_id).find((item) => item.device_id === deviceId);
  if (!current) {
    throw new Error('设备不存在或无权限访问');
  }
  return clone(refreshDerivedFields(current, user.role));
};

export const mockUpdateDeviceOwner = async (deviceId: string, ownerUserId: string | null): Promise<DeviceDetail> => {
  const owner = ownerUserId ? findUserById(ownerUserId) : null;
  deviceDetails = deviceDetails.map((device) =>
    device.device_id === deviceId
      ? refreshDerivedFields({
          ...device,
          owner_user_id: ownerUserId,
          owner_display_name: owner?.display_name || null,
        }, 'admin')
      : device,
  );
  syncDeviceSummaries();
  const current = deviceDetails.find((device) => device.device_id === deviceId);
  if (!current) {
    throw new Error('设备不存在');
  }
  return clone(refreshDerivedFields(current, 'admin'));
};

export const mockUpdateDeviceConfig = async (
  token: string,
  deviceId: string,
  payload: DeviceConfigUpdateInput,
): Promise<DeviceDetail> => {
  const user = await mockCurrentUser(token);
  if (user.role !== 'admin') {
    throw new Error('当前账号没有设备配置编辑权限');
  }

  let updatedDetail: DeviceDetail | null = null;
  deviceDetails = deviceDetails.map((device) => {
    if (device.device_id !== deviceId) {
      return device;
    }
    const merged: DeviceDetail = refreshDerivedFields({
      ...device,
      device_name: payload.device_name ?? device.device_name,
      system_prompt: payload.system_prompt ?? device.system_prompt,
      group: payload.group ?? device.group,
      llm_config: payload.llm_config ? { ...device.llm_config, ...payload.llm_config } : device.llm_config,
      tts_config: payload.tts_config ? { ...device.tts_config, ...payload.tts_config } : device.tts_config,
      asr_config: payload.asr_config ? { ...device.asr_config, ...payload.asr_config } : device.asr_config,
      memory_config: payload.memory_config ? { ...device.memory_config, ...payload.memory_config } : device.memory_config,
      content_filter: payload.content_filter
        ? {
            ...device.content_filter,
            ...payload.content_filter,
            block_keywords: payload.content_filter.block_keywords ?? device.content_filter.block_keywords,
          }
        : device.content_filter,
    }, user.role);
    updatedDetail = merged;
    return merged;
  });

  if (!updatedDetail) {
    throw new Error('设备不存在');
  }

  syncDeviceSummaries();
  return clone(updatedDetail);
};

export const mockRotateDeviceToken = async (deviceId: string) => ({
  device_id: deviceId,
  new_token: `mock-token-${deviceId}`,
  message: 'Mock token 已重置',
});

export const mockMotions = async (token: string): Promise<MotionItem[]> => {
  const user = await mockCurrentUser(token);
  return clone(visibleMotions(user.role, user.user_id));
};

export const mockCreateMotion = async (payload: MotionSaveInput): Promise<MotionItem> => {
  const nextId = motions.reduce((maxId, item) => Math.max(maxId, item.id), 0) + 1;
  const created: MotionItem = {
    id: nextId,
    name: payload.name,
    description: payload.description,
    keyframes: payload.keyframes,
    bound_device_ids: payload.device_ids,
    total_bound_devices: payload.device_ids.length,
  };
  motions = [created, ...motions];
  return clone(created);
};

export const mockUpdateMotion = async (motionId: number, payload: MotionSaveInput): Promise<MotionItem> => {
  let updated: MotionItem | null = null;
  motions = motions.map((motion) => {
    if (motion.id !== motionId) {
      return motion;
    }
    updated = {
      ...motion,
      name: payload.name,
      description: payload.description,
      keyframes: payload.keyframes,
      bound_device_ids: payload.device_ids,
      total_bound_devices: payload.device_ids.length,
    };
    return updated;
  });
  if (!updated) {
    throw new Error('动作不存在');
  }
  return clone(updated);
};

export const mockDeleteMotion = async (motionId: number) => {
  motions = motions.filter((motion) => motion.id !== motionId);
  return { deleted: true, motion_id: motionId };
};

export const mockSyncMotion = async (motionId: number, deviceIds?: string[]) => {
  const motion = motions.find((item) => item.id === motionId);
  if (!motion) {
    throw new Error('动作不存在');
  }
  const targets = deviceIds && deviceIds.length > 0 ? deviceIds : motion.bound_device_ids;
  return {
    motion_id: motionId,
    motion_name: motion.name,
    results: targets.map((deviceId) => ({
      device_id: deviceId,
      status: devices.find((device) => device.device_id === deviceId)?.online ? 'synced' : 'offline',
    })),
  };
};
