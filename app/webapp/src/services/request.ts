import { clearAccessToken, clearStoredProfile, getAccessToken } from './storage';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/v1/app';

interface RequestOptions {
  url: string;
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  data?: unknown;
  auth?: boolean;
}

const joinUrl = (base: string, path: string) => {
  if (base.endsWith('/') && path.startsWith('/')) {
    return `${base}${path.slice(1)}`;
  }
  if (!base.endsWith('/') && !path.startsWith('/')) {
    return `${base}/${path}`;
  }
  return `${base}${path}`;
};

export const request = async <T>({ url, method = 'GET', data, auth = true }: RequestOptions): Promise<T> => {
  const response = await fetch(joinUrl(API_BASE_URL, url), {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(auth && getAccessToken() ? { Authorization: `Bearer ${getAccessToken()}` } : {}),
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  });

  if (response.ok) {
    return (await response.json()) as T;
  }

  if (response.status === 401) {
    clearAccessToken();
    clearStoredProfile();
  }

  let payload: Record<string, unknown> | undefined;
  try {
    payload = (await response.json()) as Record<string, unknown>;
  } catch {
    payload = undefined;
  }
  const message = String(payload?.error || payload?.detail || `Request failed with ${response.status}`);
  throw new Error(message);
};
