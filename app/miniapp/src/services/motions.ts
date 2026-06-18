import { mockCreateMotion, mockDeleteMotion, mockMotionDetail, mockMotions, mockSyncMotion, mockUpdateMotion } from '@/data/mockApp';
import { request } from '@/services/request';
import { getAccessToken } from '@/services/storage';
import type { MotionItem, MotionSaveInput } from '@/types/app';

const bindDevices = async (motionId: number, deviceIds: string[]) => {
  if (deviceIds.length === 0) {
    return;
  }
  await request({
    url: `/motions/${motionId}/bindings`,
    method: 'POST',
    data: { device_ids: deviceIds }
  });
};

const unbindDevice = async (motionId: number, deviceId: string) => {
  await request({
    url: `/motions/${motionId}/bindings/${deviceId}`,
    method: 'DELETE'
  });
};

export const fetchMotions = async (): Promise<MotionItem[]> => {
  try {
    const response = await request<{ motions: MotionItem[] }>({ url: '/motions' });
    return response.motions;
  } catch (error) {
    console.info('[Motions] fallback to mock list', error);
    return mockMotions(getAccessToken());
  }
};

export const fetchMotionDetail = async (motionId: number): Promise<MotionItem> => {
  try {
    return await request<MotionItem>({ url: `/motions/${motionId}` });
  } catch (error) {
    console.info('[Motions] fallback to mock detail', error);
    return mockMotionDetail(getAccessToken(), motionId);
  }
};

export const saveMotion = async (motionId: number | null, payload: MotionSaveInput): Promise<MotionItem> => {
  try {
    if (motionId === null) {
      const created = await request<MotionItem>({
        url: '/motions',
        method: 'POST',
        data: {
          name: payload.name,
          description: payload.description,
          keyframes: payload.keyframes
        }
      });
      await bindDevices(created.id, payload.device_ids);
      return fetchMotionDetail(created.id);
    }

    const previous = await fetchMotionDetail(motionId);
    const updated = await request<MotionItem>({
      url: `/motions/${motionId}`,
      method: 'PATCH',
      data: {
        name: payload.name,
        description: payload.description,
        keyframes: payload.keyframes
      }
    });

    const previousSet = new Set(previous.bound_device_ids);
    const nextSet = new Set(payload.device_ids);
    const toAdd = payload.device_ids.filter((deviceId) => !previousSet.has(deviceId));
    const toRemove = previous.bound_device_ids.filter((deviceId) => !nextSet.has(deviceId));
    if (toAdd.length > 0) {
      await bindDevices(updated.id, toAdd);
    }
    for (const deviceId of toRemove) {
      await unbindDevice(updated.id, deviceId);
    }
    return fetchMotionDetail(updated.id);
  } catch (error) {
    console.info('[Motions] fallback to mock save', error);
    return motionId === null ? mockCreateMotion(payload) : mockUpdateMotion(motionId, payload);
  }
};

export const deleteMotion = async (motionId: number) => {
  try {
    return await request<{ deleted: boolean; motion_id: number }>({
      url: `/motions/${motionId}`,
      method: 'DELETE'
    });
  } catch (error) {
    console.info('[Motions] fallback to mock delete', error);
    return mockDeleteMotion(motionId);
  }
};

export const syncMotion = async (motionId: number, deviceIds?: string[]) => {
  try {
    return await request<{ motion_id: number; motion_name: string; results: Array<{ device_id: string; status: string }> }>({
      url: `/motions/${motionId}/sync`,
      method: 'POST',
      data: { device_ids: deviceIds }
    });
  } catch (error) {
    console.info('[Motions] fallback to mock sync', error);
    return mockSyncMotion(motionId, deviceIds);
  }
};
