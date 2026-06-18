import { mockDashboard } from '@/data/mockApp';
import { request } from '@/services/request';
import { getAccessToken } from '@/services/storage';
import type { DashboardPayload } from '@/types/app';

export const fetchDashboard = async (): Promise<DashboardPayload> => {
  try {
    return await request<DashboardPayload>({ url: '/dashboard' });
  } catch (error) {
    console.info('[Dashboard] fallback to mock dashboard', error);
    return mockDashboard(getAccessToken());
  }
};
