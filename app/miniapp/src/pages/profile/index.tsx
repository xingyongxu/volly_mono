import React from 'react';
import Taro from '@tarojs/taro';
import { View, Text, Button } from '@tarojs/components';
import PageHeader from '@/components/PageHeader';
import SectionCard from '@/components/SectionCard';
import StatusTag from '@/components/StatusTag';
import { demoAccounts } from '@/data/mockApp';
import { logout } from '@/services/auth';
import { useAuthStore } from '@/store/auth';
import { roleLabelMap } from '@/utils/format';
import styles from './index.module.scss';

export default function ProfilePage() {
  const profile = useAuthStore((state) => state.profile);
  const clearSession = useAuthStore((state) => state.clearSession);

  const handleLogout = async () => {
    await logout();
    clearSession();
    Taro.reLaunch({ url: '/pages/login/index' });
  };

  return (
    <View className={styles.page}>
      <PageHeader title='我的账号' subtitle='当前小程序先服务管理员，但普通用户登录和设备权限边界已经预留。' />

      <View className={styles.profileCard}>
        <Text className={styles.name}>{profile?.display_name || '未登录'}</Text>
        <Text className={styles.meta}>{profile ? `${profile.username} / 名下设备 ${profile.owned_device_count} 台` : '请先登录控制台'}</Text>
        {profile ? <StatusTag tone='primary' text={roleLabelMap[profile.role]} /> : null}
      </View>

      <SectionCard title='权限说明'>
        <View className={styles.row}>
          <Text>设备范围</Text>
          <Text>{profile?.device_scope === 'all' ? '全部设备' : '仅 owner 名下设备'}</Text>
        </View>
        <View className={styles.row}>
          <Text>微信账号绑定</Text>
          <Text>{profile?.wechat_openid_bound ? '已绑定' : '待接入'}</Text>
        </View>
      </SectionCard>

      <SectionCard title='演示账号'>
        {demoAccounts.map((item) => (
          <View className={styles.row} key={item.username}>
            <Text>{item.role}</Text>
            <Text>{item.username} / {item.password}</Text>
          </View>
        ))}
      </SectionCard>

      <Button className={styles.logoutButton} onClick={handleLogout}>退出登录</Button>
      <Button className={styles.loginButton} onClick={() => Taro.reLaunch({ url: '/pages/login/index' })}>切换账号</Button>
    </View>
  );
}
