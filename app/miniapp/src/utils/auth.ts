import Taro from '@tarojs/taro';
import { getAccessToken } from '@/services/storage';

export const ensureLogin = (): boolean => {
  const token = getAccessToken();
  if (!token) {
    Taro.reLaunch({ url: '/pages/login/index' });
    return false;
  }
  return true;
};
