import Taro from '@tarojs/taro';

export const ACCESS_TOKEN_KEY = 'volly_access_token';
export const PROFILE_KEY = 'volly_profile';

export const getAccessToken = (): string => Taro.getStorageSync(ACCESS_TOKEN_KEY) || '';

export const setAccessToken = (value: string) => {
  Taro.setStorageSync(ACCESS_TOKEN_KEY, value);
};

export const clearAccessToken = () => {
  Taro.removeStorageSync(ACCESS_TOKEN_KEY);
};

export const getStoredProfile = <T>() => Taro.getStorageSync(PROFILE_KEY) as T | null;

export const setStoredProfile = <T>(value: T) => {
  Taro.setStorageSync(PROFILE_KEY, value);
};

export const clearStoredProfile = () => {
  Taro.removeStorageSync(PROFILE_KEY);
};
