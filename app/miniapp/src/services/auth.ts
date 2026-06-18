import { mockCurrentUser, mockLogin, mockLogout } from '@/data/mockApp';
import { request } from '@/services/request';
import { clearAccessToken, clearStoredProfile, getAccessToken, setAccessToken, setStoredProfile } from '@/services/storage';
import type { LoginResult, UserProfile } from '@/types/app';

export const login = async (username: string, password: string): Promise<LoginResult> => {
  try {
    const response = await request<{ access_token: string; user: UserProfile }>({
      url: '/auth/login',
      method: 'POST',
      data: { username, password },
      auth: false
    });
    return {
      ...response,
      source: 'api'
    };
  } catch (error) {
    console.info('[Auth] fallback to mock login', error);
    return mockLogin(username, password);
  }
};

export const persistSession = (accessToken: string, user: UserProfile) => {
  setAccessToken(accessToken);
  setStoredProfile(user);
};

export const fetchCurrentUser = async (): Promise<UserProfile> => {
  const token = getAccessToken();
  if (!token) {
    throw new Error('No access token');
  }

  try {
    const response = await request<{ user: UserProfile }>({
      url: '/auth/me'
    });
    return response.user;
  } catch (error) {
    console.info('[Auth] fallback to mock current user', error);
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
    console.info('[Auth] fallback to mock logout', error);
    if (token) {
      await mockLogout(token);
    }
  } finally {
    clearAccessToken();
    clearStoredProfile();
  }
};
