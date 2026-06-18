import type { DashboardPayload, DeviceDetail, DeviceSummary, LoginResult, MotionItem, MotionKeyframe, MotionSaveInput, UserProfile, UserRole } from '@/types/app';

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
    owned_device_count: 0
  },
  {
    user_id: 'user_001',
    username: 'user_demo',
    display_name: '普通用户演示账号',
    role: 'user',
    device_scope: 'owned',
    wechat_openid_bound: false,
    owned_device_count: 2
  }
];

let devices: DeviceSummary[] = [
  { device_id: 'teddy_001', group: 'stable', owner_user_id: 'user_001', owner_display_name: '普通用户演示账号', llm_provider: 'volcengine', has_routing: true, online: true },
  { device_id: 'teddy_002', group: 'beta', owner_user_id: null, owner_display_name: null, llm_provider: 'volcengine', has_routing: false, online: false },
  { device_id: 'teddy_003', group: 'stable', owner_user_id: 'user_001', owner_display_name: '普通用户演示账号', llm_provider: 'mock', has_routing: false, online: true },
  { device_id: 'teddy_004', group: 'canary', owner_user_id: null, owner_display_name: null, llm_provider: 'ernie', has_routing: true, online: false },
  { device_id: 'teddy_005', group: 'stable', owner_user_id: null, owner_display_name: null, llm_provider: 'spark', has_routing: false, online: false },
  { device_id: 'teddy_006', group: 'stable', owner_user_id: null, owner_display_name: null, llm_provider: 'volcengine', has_routing: true, online: true },
  { device_id: 'teddy_007', group: 'beta', owner_user_id: null, owner_display_name: null, llm_provider: 'xfyun', has_routing: false, online: false },
  { device_id: 'teddy_008', group: 'stable', owner_user_id: null, owner_display_name: null, llm_provider: 'volcengine', has_routing: true, online: true },
  { device_id: 'teddy_009', group: 'stable', owner_user_id: null, owner_display_name: null, llm_provider: 'volcengine', has_routing: false, online: false },
  { device_id: 'teddy_010', group: 'canary', owner_user_id: null, owner_display_name: null, llm_provider: 'mock', has_routing: false, online: true }
];

const defaultKeyframes: MotionKeyframe[] = [
  { channel: 1, angle: 30, duration_ms: 300, easing: 'ease-in' },
  { channel: 1, angle: 90, duration_ms: 500, easing: 'ease-out' }
];

let motions: MotionItem[] = [
  { id: 1, name: 'hello_wave', description: '抬手打招呼', keyframes: defaultKeyframes, bound_device_ids: ['teddy_001', 'teddy_006'], total_bound_devices: 2 },
  { id: 2, name: 'happy_nod', description: '轻快点头', keyframes: defaultKeyframes, bound_device_ids: ['teddy_003'], total_bound_devices: 1 },
  { id: 3, name: 'sleep_mode', description: '进入休眠姿态', keyframes: defaultKeyframes, bound_device_ids: ['teddy_001', 'teddy_008'], total_bound_devices: 2 }
];

const sessions = new Map<string, MockSession>();

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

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

const visibleDevices = (role: UserRole, userId: string) => role === 'admin'
  ? devices
  : devices.filter((device) => device.owner_user_id === userId);

const visibleMotions = (role: UserRole, userId: string) => {
  const allowedDeviceIds = new Set(visibleDevices(role, userId).map((device) => device.device_id));
  return role === 'admin'
    ? motions
    : motions.filter((motion) => motion.bound_device_ids.some((deviceId) => allowedDeviceIds.has(deviceId)));
};

export const mockLogin = async (username: string, password: string): Promise<LoginResult> => {
  const accepted = (username === 'admin' && password === 'admin123') || (username === 'user_demo' && password === 'user123');
  if (!accepted) {
    throw new Error('演示账号或密码错误');
  }

  const user = users.find((item) => item.username === username);
  if (!user) {
    throw new Error('演示账号不存在');
  }

  const accessToken = `mock-${user.user_id}`;
  sessions.set(accessToken, {
    access_token: accessToken,
    user_id: user.user_id
  });

  return {
    access_token: accessToken,
    user: clone(user),
    source: 'mock'
  };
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
      connected_motion_total: currentMotions.filter((item) => item.bound_device_ids.length > 0).length
    },
    recent_devices: clone(currentDevices.slice(0, 4)),
    quick_actions: [
      { title: '设备总览', page: '/pages/devices/index' },
      { title: '动作编排', page: '/pages/motions/index' },
      { title: '账号权限', page: '/pages/profile/index' }
    ],
    capability_hints: user.role === 'admin'
      ? ['可查看全部设备', '可编辑 motions 并同步到在线设备', '已预留普通用户设备归属权限']
      : ['当前仅能查看名下设备', '设备归属来自 owner_user_id', '可继续扩展微信 openid 登录']
  };
};

export const mockUsers = async (): Promise<UserProfile[]> => {
  hydrateUserOwnership();
  return clone(users);
};

export const mockDevices = async (token: string): Promise<DeviceSummary[]> => {
  const user = await mockCurrentUser(token);
  hydrateUserOwnership();
  return clone(visibleDevices(user.role, user.user_id));
};

export const mockDeviceDetail = async (token: string, deviceId: string): Promise<DeviceDetail> => {
  const user = await mockCurrentUser(token);
  const current = visibleDevices(user.role, user.user_id).find((item) => item.device_id === deviceId);
  if (!current) {
    throw new Error('设备不存在或无权限访问');
  }
  return {
    ...clone(current),
    tts_provider: 'volcengine',
    asr_provider: 'volcengine',
    memory_max_turns: 20,
    content_filter_enabled: true,
    system_prompt_preview: '你是 Volly 设备上的语音角色，回复简短有趣。',
    accessible_actions: user.role === 'admin' ? ['rotate_token', 'update_owner', 'view_motions'] : ['view_motions']
  };
};

export const mockUpdateDeviceOwner = async (deviceId: string, ownerUserId: string | null): Promise<DeviceDetail> => {
  const owner = ownerUserId ? findUserById(ownerUserId) : null;
  devices = devices.map((device) => device.device_id === deviceId
    ? { ...device, owner_user_id: ownerUserId, owner_display_name: owner?.display_name || null }
    : device);
  hydrateUserOwnership();
  const current = devices.find((device) => device.device_id === deviceId);
  if (!current) {
    throw new Error('设备不存在');
  }
  return {
    ...clone(current),
    tts_provider: 'volcengine',
    asr_provider: 'volcengine',
    memory_max_turns: 20,
    content_filter_enabled: true,
    system_prompt_preview: '你是 Volly 设备上的语音角色，回复简短有趣。',
    accessible_actions: ['rotate_token', 'update_owner', 'view_motions']
  };
};

export const mockRotateDeviceToken = async (deviceId: string) => ({
  device_id: deviceId,
  new_token: `mock-token-${deviceId}`,
  message: 'Mock token 已重置'
});

export const mockMotions = async (token: string): Promise<MotionItem[]> => {
  const user = await mockCurrentUser(token);
  return clone(visibleMotions(user.role, user.user_id));
};

export const mockMotionDetail = async (token: string, motionId: number): Promise<MotionItem> => {
  const user = await mockCurrentUser(token);
  const motion = visibleMotions(user.role, user.user_id).find((item) => item.id === motionId);
  if (!motion) {
    throw new Error('动作不存在');
  }
  return clone(motion);
};

export const mockCreateMotion = async (payload: MotionSaveInput): Promise<MotionItem> => {
  const nextId = motions.reduce((maxId, item) => Math.max(maxId, item.id), 0) + 1;
  const created: MotionItem = {
    id: nextId,
    name: payload.name,
    description: payload.description,
    keyframes: payload.keyframes,
    bound_device_ids: payload.device_ids,
    total_bound_devices: payload.device_ids.length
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
      total_bound_devices: payload.device_ids.length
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
      status: devices.find((device) => device.device_id === deviceId)?.online ? 'synced' : 'offline'
    }))
  };
};

export const demoAccounts = [
  { role: '管理员', username: 'admin', password: 'admin123' },
  { role: '普通用户', username: 'user_demo', password: 'user123' }
];
