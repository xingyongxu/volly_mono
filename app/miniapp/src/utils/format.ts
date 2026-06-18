import type { UserRole } from '@/types/app';

export const roleLabelMap: Record<UserRole, string> = {
  admin: '管理员',
  user: '普通用户'
};

export const boolLabel = (value: boolean) => value ? '已开启' : '未开启';
