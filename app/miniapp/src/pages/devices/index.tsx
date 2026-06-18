import React, { useCallback, useMemo, useState } from 'react';
import classNames from 'classnames';
import Taro, { useDidShow, usePullDownRefresh } from '@tarojs/taro';
import { View, Text, Input, Button } from '@tarojs/components';
import EmptyState from '@/components/EmptyState';
import PageHeader from '@/components/PageHeader';
import StatusTag from '@/components/StatusTag';
import { fetchDevices } from '@/services/devices';
import { ensureLogin } from '@/utils/auth';
import { useAuthStore } from '@/store/auth';
import type { DeviceSummary } from '@/types/app';
import styles from './index.module.scss';

type StatusFilter = 'all' | 'online' | 'offline';

export default function DevicesPage() {
  const profile = useAuthStore((state) => state.profile);
  const [devices, setDevices] = useState<DeviceSummary[]>([]);
  const [keyword, setKeyword] = useState('');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');

  const loadDevices = useCallback(async () => {
    if (!ensureLogin()) {
      return;
    }
    try {
      const result = await fetchDevices();
      setDevices(result);
    } catch (error) {
      console.error('[Devices] load failed', error);
      Taro.showToast({ title: '设备加载失败', icon: 'none' });
    } finally {
      Taro.stopPullDownRefresh();
    }
  }, []);

  useDidShow(() => {
    loadDevices();
  });

  usePullDownRefresh(() => {
    loadDevices();
  });

  const filteredDevices = useMemo(() => devices.filter((device) => {
    const matchKeyword = device.device_id.toLowerCase().includes(keyword.toLowerCase())
      || String(device.owner_display_name || '').includes(keyword);
    const matchStatus = statusFilter === 'all'
      ? true
      : statusFilter === 'online'
        ? device.online
        : !device.online;
    return matchKeyword && matchStatus;
  }), [devices, keyword, statusFilter]);

  return (
    <View className={styles.page}>
      <PageHeader title='设备管理' subtitle={profile?.role === 'admin' ? '管理员可查看全部设备并分配 owner。' : '普通用户只看自己名下设备。'} />

      <View className={styles.searchCard}>
        <Input
          className={styles.searchInput}
          placeholder='搜索 device_id 或 owner'
          value={keyword}
          onInput={(event) => setKeyword(event.detail.value)}
        />
        <View className={styles.filterRow}>
          {[
            ['all', '全部'],
            ['online', '在线'],
            ['offline', '离线']
          ].map(([value, label]) => (
            <Button
              key={value}
              className={classNames(styles.filterButton, statusFilter === value && styles.filterButtonActive)}
              onClick={() => setStatusFilter(value as StatusFilter)}
            >
              {label}
            </Button>
          ))}
        </View>
      </View>

      <View className={styles.list}>
        {filteredDevices.length ? filteredDevices.map((device) => (
          <View className={styles.deviceCard} key={device.device_id}>
            <View className={styles.cardTop}>
              <View className={styles.deviceMeta}>
                <Text className={styles.deviceName}>{device.device_id}</Text>
                <Text className={styles.deviceDesc}>owner: {device.owner_display_name || '未分配'} / group: {device.group}</Text>
              </View>
              <StatusTag tone={device.online ? 'success' : 'warning'} text={device.online ? '在线' : '离线'} />
            </View>
            <View className={styles.cardBottom}>
              <Text className={styles.deviceExtra}>LLM: {device.llm_provider} / 路由: {device.has_routing ? '已开启' : '关闭'}</Text>
              <Button className={styles.viewButton} onClick={() => Taro.navigateTo({ url: `/pages/device-detail/index?device_id=${device.device_id}` })}>查看详情</Button>
            </View>
          </View>
        )) : <EmptyState title='暂无可见设备' description='管理员可查看全部设备，普通用户仅展示 owner_user_id 归属到自己的设备。' />}
      </View>
    </View>
  );
}
