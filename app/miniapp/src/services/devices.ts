import { mockDeviceDetail, mockDevices, mockRotateDeviceToken, mockUpdateDeviceOwner, mockUsers } from '@/data/mockApp';
import { request } from '@/services/request';
import { getAccessToken } from '@/services/storage';
import type { DeviceDetail, DeviceSummary, UserListResponseItem } from '@/types/app';

export const fetchDevices = async (): Promise<DeviceSummary[]> => {
  try {
    const response = await request<{ devices: DeviceSummary[] }>({ url: '/devices' });
    return response.devices;
  } catch (error) {
    console.info('[Devices] fallback to mock list', error);
    return mockDevices(getAccessToken());
  }
};

export const fetchDeviceDetail = async (deviceId: string): Promise<DeviceDetail> => {
  try {
    return await request<DeviceDetail>({ url: `/devices/${deviceId}` });
  } catch (error) {
    console.info('[Devices] fallback to mock detail', error);
    return mockDeviceDetail(getAccessToken(), deviceId);
  }
};

export const fetchAssignableUsers = async (): Promise<UserListResponseItem[]> => {
  try {
    const response = await request<{ users: UserListResponseItem[] }>({ url: '/users' });
    return response.users;
  } catch (error) {
    console.info('[Devices] fallback to mock users', error);
    return mockUsers();
  }
};

export const updateDeviceOwner = async (deviceId: string, ownerUserId: string | null): Promise<DeviceDetail> => {
  try {
    return await request<DeviceDetail>({
      url: `/devices/${deviceId}/owner`,
      method: 'PATCH',
      data: { owner_user_id: ownerUserId }
    });
  } catch (error) {
    console.info('[Devices] fallback to mock update owner', error);
    return mockUpdateDeviceOwner(deviceId, ownerUserId);
  }
};

export const rotateDeviceToken = async (deviceId: string): Promise<{ device_id: string; new_token: string; message: string }> => {
  try {
    return await request<{ device_id: string; new_token: string; message: string }>({
      url: `/devices/${deviceId}/rotate_token`,
      method: 'POST'
    });
  } catch (error) {
    console.info('[Devices] fallback to mock rotate token', error);
    return mockRotateDeviceToken(deviceId);
  }
};
