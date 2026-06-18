import React, { useCallback, useState } from 'react';
import Taro, { useDidShow, usePullDownRefresh } from '@tarojs/taro';
import { View, Text, Button } from '@tarojs/components';
import EmptyState from '@/components/EmptyState';
import PageHeader from '@/components/PageHeader';
import SectionCard from '@/components/SectionCard';
import StatusTag from '@/components/StatusTag';
import { fetchDashboard } from '@/services/dashboard';
import { openPage } from '@/services/request';
import { useAuthStore } from '@/store/auth';
import { ensureLogin } from '@/utils/auth';
import { roleLabelMap } from '@/utils/format';
import type { DashboardPayload } from '@/types/app';
import styles from './index.module.scss';

export default function HomePage() {
  const profile = useAuthStore((state) => state.profile);
  const refreshProfile = useAuthStore((state) => state.refreshProfile);
  const [dashboard, setDashboard] = useState<DashboardPayload | null>(null);
  const [loading, setLoading] = useState(false);

  const loadDashboard = useCallback(async () => {
    if (!ensureLogin()) {
      return;
    }
    setLoading(true);
    try {
      const latestProfile = profile || await refreshProfile();
      if (!latestProfile) {
        return;
      }
      const result = await fetchDashboard();
      setDashboard(result);
    } catch (error) {
      console.error('[Home] load dashboard failed', error);
      Taro.showToast({ title: '加载失败', icon: 'none' });
    } finally {
      setLoading(false);
      Taro.stopPullDownRefresh();
    }
  }, [profile, refreshProfile]);

  useDidShow(() => {
    loadDashboard();
  });

  usePullDownRefresh(() => {
    loadDashboard();
  });

  const currentProfile = dashboard?.profile || profile;

  return (
    <View className={styles.page}>
      <PageHeader
        title='Volly 控制台'
        subtitle='管理员先支持全量设备与 motions 管理，普通用户已按 owner_user_id 预留独立设备权限。'
        extra={currentProfile ? <StatusTag tone='primary' text={roleLabelMap[currentProfile.role]} /> : null}
      />

      <View className={styles.heroCard}>
        <Text className={styles.heroTitle}>{currentProfile ? `${currentProfile.display_name}，欢迎回来` : '正在连接控制台'}</Text>
        <Text className={styles.heroDesc}>当前工作流适合先做管理员后台，再逐步接入微信登录与普通用户设备归属。</Text>
      </View>

      <View className={styles.statsGrid}>
        {[
          ['可见设备', String(dashboard?.stats.visible_device_total || 0)],
          ['在线设备', String(dashboard?.stats.online_device_total || 0)],
          ['动作总数', String(dashboard?.stats.motion_total || 0)],
          ['已归属设备', String(dashboard?.stats.owned_device_total || 0)]
        ].map(([label, value]) => (
          <View className={styles.statCard} key={label}>
            <Text className={styles.statValue}>{value}</Text>
            <Text className={styles.statLabel}>{label}</Text>
          </View>
        ))}
      </View>

      <SectionCard title='快捷入口' subtitle={loading ? '正在同步最新状态...' : '常用管理入口'}>
        <View className={styles.quickActions}>
          {(dashboard?.quick_actions || []).map((action) => (
            <Button key={action.page} className={styles.actionButton} onClick={() => openPage(action.page)}>
              {action.title}
            </Button>
          ))}
        </View>
      </SectionCard>

      <SectionCard title='最近设备' subtitle='优先展示你当前权限范围内最常用的设备'>
        {dashboard?.recent_devices?.length ? dashboard.recent_devices.map((device) => (
          <View className={styles.deviceItem} key={device.device_id} onClick={() => Taro.navigateTo({ url: `/pages/device-detail/index?device_id=${device.device_id}` })}>
            <View className={styles.deviceMeta}>
              <Text className={styles.deviceName}>{device.device_id}</Text>
              <Text className={styles.deviceDesc}>{device.owner_display_name || '未分配 owner'} / {device.llm_provider}</Text>
            </View>
            <StatusTag tone={device.online ? 'success' : 'warning'} text={device.online ? '在线' : '离线'} />
          </View>
        )) : <EmptyState title='还没有设备数据' description='先去设备页查看全部设备，或启动后端接口获取真实状态。' />}
      </SectionCard>

      <SectionCard title='权限提示' subtitle='为了后续普通用户登录，这里直接展示当前能力边界'>
        {(dashboard?.capability_hints || []).map((item) => (
          <View className={styles.hintItem} key={item}>
            <View className={styles.hintMeta}>
              <Text className={styles.hintTitle}>{item}</Text>
              <Text className={styles.hintDesc}>当前小程序已保留后续微信 openid 与按设备归属授权的扩展点。</Text>
            </View>
          </View>
        ))}
      </SectionCard>
    </View>
  );
}
