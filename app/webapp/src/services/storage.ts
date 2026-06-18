import type { UserProfile } from '../types/app';

const ACCESS_TOKEN_KEY = 'volly_web_access_token';
const PROFILE_KEY = 'volly_web_profile';

export const getAccessToken = (): string => window.localStorage.getItem(ACCESS_TOKEN_KEY) || '';

export const setAccessToken = (value: string) => {
  window.localStorage.setItem(ACCESS_TOKEN_KEY, value);
};

export const clearAccessToken = () => {
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
};

export const getStoredProfile = (): UserProfile | null => {
  const raw = window.localStorage.getItem(PROFILE_KEY);
  if (!raw) {
    return null;
  }
  try {
    return JSON.parse(raw) as UserProfile;
  } catch {
    return null;
  }
};

export const setStoredProfile = (value: UserProfile) => {
  window.localStorage.setItem(PROFILE_KEY, JSON.stringify(value));
};

export const clearStoredProfile = () => {
  window.localStorage.removeItem(PROFILE_KEY);
};
