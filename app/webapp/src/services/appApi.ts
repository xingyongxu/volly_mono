import {
  demoAccounts,
  mockCreateMotion,
  mockCurrentUser,
  mockDashboard,
  mockDeleteMotion,
  mockDeviceDetail,
  mockDevices,
  mockLogin,
  mockLogout,
  mockMotions,
  mockRotateDeviceToken,
  mockSyncMotion,
  mockUpdateDeviceConfig,
  mockUpdateDeviceOwner,
  mockUpdateMotion,
  mockUsers,
} from '../data/mockApp';
import type {
  DashboardPayload,
  DeviceConfigUpdateInput,
  DeviceDetail,
  DeviceSummary,
  LoginResult,
  MotionItem,
  MotionSaveInput,
  UserListResponseItem,
  UserProfile,
} from '../types/app';
import { request } from './request';
import { getAccessToken } from './storage';

export { demoAccounts };

export const login = async (username: string, password: string): Promise<LoginResult> => {
  try {
    const response = await request<{ access_token: string; user: UserProfile }>({
      url: '/auth/login',
      method: 'POST',
      data: { username, password },
      auth: false,
    });
    return { ...response, source: 'api' };
  } catch (error) {
    console.info('[WebAuth] fallback to mock login', error);
    return mockLogin(username, password);
  }
};

export const fetchCurrentUser = async (): Promise<UserProfile> => {
  const token = getAccessToken();
  if (!token) {
    throw new Error('No access token');
  }
  try {
    const response = await request<{ user: UserProfile }>({ url: '/auth/me' });
    return response.user;
  } catch (error) {
    console.info('[WebAuth] fallback to mock me', error);
    return mockCurrentUser(token);
  }
};

export const logout = async () => {
  const token = getAccessToken();
  try {
    if (token) {
      await request({ url: '/auth/logout', method: 'POST' });
    }
  } catch (error) {
    console.info('[WebAuth] fallback to mock logout', error);
    if (token) {
      await mockLogout(token);
    }
  }
};

export const fetchDashboard = async (): Promise<DashboardPayload> => {
  try {
    return await request<DashboardPayload>({ url: '/dashboard' });
  } catch (error) {
    console.info('[WebDashboard] fallback to mock dashboard', error);
    return mockDashboard(getAccessToken());
  }
};

export const fetchDevices = async (): Promise<DeviceSummary[]> => {
  try {
    const response = await request<{ devices: DeviceSummary[] }>({ url: '/devices' });
    return response.devices;
  } catch (error) {
    console.info('[WebDevices] fallback to mock devices', error);
    return mockDevices(getAccessToken());
  }
};

export const fetchDeviceDetail = async (deviceId: string): Promise<DeviceDetail> => {
  try {
    return await request<DeviceDetail>({ url: `/devices/${deviceId}` });
  } catch (error) {
    console.info('[WebDevices] fallback to mock detail', error);
    return mockDeviceDetail(getAccessToken(), deviceId);
  }
};

export const fetchAssignableUsers = async (): Promise<UserListResponseItem[]> => {
  try {
    const response = await request<{ users: UserListResponseItem[] }>({ url: '/users' });
    return response.users;
  } catch (error) {
    console.info('[WebDevices] fallback to mock users', error);
    return mockUsers();
  }
};

export const updateDeviceOwner = async (deviceId: string, ownerUserId: string | null): Promise<DeviceDetail> => {
  try {
    return await request<DeviceDetail>({
      url: `/devices/${deviceId}/owner`,
      method: 'PATCH',
      data: { owner_user_id: ownerUserId },
    });
  } catch (error) {
    console.info('[WebDevices] fallback to mock owner update', error);
    return mockUpdateDeviceOwner(deviceId, ownerUserId);
  }
};

export const updateDeviceConfig = async (deviceId: string, payload: DeviceConfigUpdateInput): Promise<DeviceDetail> => {
  try {
    return await request<DeviceDetail>({
      url: `/devices/${deviceId}`,
      method: 'PATCH',
      data: payload,
    });
  } catch (error) {
    console.info('[WebDevices] fallback to mock config update', error);
    return mockUpdateDeviceConfig(getAccessToken(), deviceId, payload);
  }
};

export const rotateDeviceToken = async (deviceId: string): Promise<{ device_id: string; new_token: string; message: string }> => {
  try {
    return await request<{ device_id: string; new_token: string; message: string }>({
      url: `/devices/${deviceId}/rotate_token`,
      method: 'POST',
    });
  } catch (error) {
    console.info('[WebDevices] fallback to mock rotate token', error);
    return mockRotateDeviceToken(deviceId);
  }
};

export const fetchMotions = async (): Promise<MotionItem[]> => {
  try {
    const response = await request<{ motions: MotionItem[] }>({ url: '/motions' });
    return response.motions;
  } catch (error) {
    console.info('[WebMotions] fallback to mock motions', error);
    return mockMotions(getAccessToken());
  }
};

export const saveMotion = async (motionId: number | null, payload: MotionSaveInput): Promise<MotionItem> => {
  try {
    if (motionId === null) {
      const created = await request<MotionItem>({
        url: '/motions',
        method: 'POST',
        data: { name: payload.name, description: payload.description, keyframes: payload.keyframes },
      });
      if (payload.device_ids.length > 0) {
        await request({ url: `/motions/${created.id}/bindings`, method: 'POST', data: { device_ids: payload.device_ids } });
      }
      return created;
    }

    const updated = await request<MotionItem>({
      url: `/motions/${motionId}`,
      method: 'PATCH',
      data: { name: payload.name, description: payload.description, keyframes: payload.keyframes },
    });
    await request({ url: `/motions/${motionId}/bindings`, method: 'POST', data: { device_ids: payload.device_ids } });
    return updated;
  } catch (error) {
    console.info('[WebMotions] fallback to mock save', error);
    return motionId === null ? mockCreateMotion(payload) : mockUpdateMotion(motionId, payload);
  }
};

export const deleteMotion = async (motionId: number) => {
  try {
    return await request<{ deleted: boolean; motion_id: number }>({ url: `/motions/${motionId}`, method: 'DELETE' });
  } catch (error) {
    console.info('[WebMotions] fallback to mock delete', error);
    return mockDeleteMotion(motionId);
  }
};

export const syncMotion = async (motionId: number, deviceIds?: string[]) => {
  try {
    return await request<{ motion_id: number; motion_name: string; results: Array<{ device_id: string; status: string }> }>({
      url: `/motions/${motionId}/sync`,
      method: 'POST',
      data: { device_ids: deviceIds },
    });
  } catch (error) {
    console.info('[WebMotions] fallback to mock sync', error);
    return mockSyncMotion(motionId, deviceIds);
  }
};
