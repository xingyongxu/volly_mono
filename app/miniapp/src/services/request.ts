import Taro, { request as taroRequest } from '@tarojs/taro';
import { clearAccessToken, clearStoredProfile, getAccessToken } from '@/services/storage';

const API_BASE_URL = 'http://127.0.0.1:8000/v1/app';

interface RequestOptions {
  url: string;
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  data?: Record<string, unknown> | Array<unknown> | string;
  auth?: boolean;
}

export const request = async <T>({ url, method = 'GET', data, auth = true }: RequestOptions): Promise<T> => {
  try {
    const response = await taroRequest<T>({
      url: `${API_BASE_URL}${url}`,
      method,
      data,
      timeout: 8000,
      header: auth && getAccessToken() ? {
        Authorization: `Bearer ${getAccessToken()}`
      } : {}
    });

    if (response.statusCode >= 200 && response.statusCode < 300) {
      return response.data;
    }

    if (response.statusCode === 401) {
      clearAccessToken();
      clearStoredProfile();
    }

    const payload = response.data as Record<string, unknown> | undefined;
    const message = String(payload?.error || payload?.detail || `Request failed with ${response.statusCode}`);
    throw new Error(message);
  } catch (error) {
    console.error('[Request] network error', { url, method, error });
    throw error instanceof Error ? error : new Error('Network error');
  }
};

export const openPage = async (url: string) => {
  if (url.startsWith('/pages/') && !url.includes('?') && ['/pages/home/index', '/pages/devices/index', '/pages/motions/index', '/pages/profile/index'].includes(url)) {
    await Taro.switchTab({ url });
    return;
  }
  await Taro.navigateTo({ url });
};
