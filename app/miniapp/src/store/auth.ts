import { create } from 'zustand';
import { fetchCurrentUser, persistSession } from '@/services/auth';
import { getAccessToken, getStoredProfile } from '@/services/storage';
import type { UserProfile } from '@/types/app';

interface AuthState {
  accessToken: string;
  profile: UserProfile | null;
  initialized: boolean;
  hydrate: () => Promise<void>;
  setSession: (accessToken: string, profile: UserProfile) => void;
  clearSession: () => void;
  refreshProfile: () => Promise<UserProfile | null>;
}

export const useAuthStore = create<AuthState>((set) => ({
  accessToken: '',
  profile: null,
  initialized: false,
  hydrate: async () => {
    const accessToken = getAccessToken();
    const profile = getStoredProfile<UserProfile>();
    set({ accessToken, profile: profile || null, initialized: true });
  },
  setSession: (accessToken, profile) => {
    persistSession(accessToken, profile);
    set({ accessToken, profile, initialized: true });
  },
  clearSession: () => {
    set({ accessToken: '', profile: null, initialized: true });
  },
  refreshProfile: async () => {
    const accessToken = getAccessToken();
    if (!accessToken) {
      set({ accessToken: '', profile: null, initialized: true });
      return null;
    }

    const profile = await fetchCurrentUser();
    persistSession(accessToken, profile);
    set({ accessToken, profile, initialized: true });
    return profile;
  }
}));
