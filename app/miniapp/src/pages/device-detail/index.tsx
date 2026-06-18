import React, { useCallback, useEffect, useMemo, useState } from 'react';
import Taro from '@tarojs/taro';
import { View, Text, Button } from '@tarojs/components';
import PageHeader from '@/components/PageHeader';
import SectionCard from '@/components/SectionCard';
import StatusTag from '@/components/StatusTag';
import { fetchAssignableUsers, fetchDeviceDetail, rotateDeviceToken, updateDeviceOwner } from '@/services/devices';
import { useAuthStore } from '@/store/auth';
import { boolLabel } from '@/utils/format';
import type { DeviceDetail, UserListResponseItem } from '@/types/app';
import styles from './index.module.scss';

export default function DeviceDetailPage() {
  const profile = useAuthStore((state) => state.profile);
  const [detail, setDetail] = useState<DeviceDetail | null>(null);
  const [users, setUsers] = useState<UserListResponseItem[]>([]);
  const deviceId = useMemo(() => Taro.getCurrentInstance().router?.params?.device_id || '', []);

  const loadDetail = useCallback(async () => {
    if (!deviceId) {
      return;
    }
    try {
      const result = await fetchDeviceDetail(deviceId);
      setDetail(result);
      if (profile?.role === 'admin') {
        const list = await fetchAssignableUsers();
        setUsers(list.filter((item) => item.role === 'user'));
      }
    } catch (error) {
      console.error('[DeviceDetail] load failed', error);
      Taro.showToast({ title: '设备详情加载失败', icon: 'none' });
    }
  }, [deviceId, profile?.role]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const handleAssignOwner = async () => {
    if (!detail) {
      return;
    }
    try {
      const labels = users.map((user) => `${user.display_name} (${user.username})`);
      const result = await Taro.showActionSheet({ itemList: [...labels, '清空 owner'] });
      const picked = users[result.tapIndex];
      const ownerUserId = picked ? picked.user_id : null;
      const updated = await updateDeviceOwner(detail.device_id, ownerUserId);
      setDetail(updated);
      Taro.showToast({ title: '归属已更新', icon: 'success' });
    } catch (error) {
      if (error && typeof error === 'object' && 'errMsg' in error) {
        return;
      }
      console.error('[DeviceDetail] update owner failed', error);
      Taro.showToast({ title: '归属更新失败', icon: 'none' });
    }
  };

  const handleRotateToken = async () => {
    if (!detail) {
      return;
    }
    try {
      const result = await rotateDeviceToken(detail.device_id);
      await Taro.showModal({
        title: '新 Token',
        content: result.new_token,
        showCancel: false
      });
    } catch (error) {
      console.error('[DeviceDetail] rotate token failed', error);
      Taro.showToast({ title: 'Token 重置失败', icon: 'none' });
    }
  };

  if (!detail) {
    return <View className={styles.page}><Text>正在加载设备详情...</Text></View>;
  }

  return (
    <View className={styles.page}>
      <PageHeader title={detail.device_id} subtitle='设备归属由 owner_user_id 控制，普通用户只可访问归属到自己的设备。' extra={<StatusTag tone={detail.online ? 'success' : 'warning'} text={detail.online ? '在线' : '离线'} />} />

      <SectionCard title='基础信息'>
        <View className={styles.metaList}>
          <View>
            <Text className={styles.metaLabel}>设备归属</Text>
            <Text className={styles.metaValue}>{detail.owner_display_name || '未分配 owner'}</Text>
          </View>
          <View>
            <Text className={styles.metaLabel}>Provider</Text>
            <Text className={styles.metaValue}>LLM {detail.llm_provider} / ASR {detail.asr_provider} / TTS {detail.tts_provider}</Text>
          </View>
          <View>
            <Text className={styles.metaLabel}>内容过滤</Text>
            <Text className={styles.metaValue}>{boolLabel(detail.content_filter_enabled)} / 记忆轮数 {detail.memory_max_turns}</Text>
          </View>
          <View>
            <Text className={styles.metaLabel}>系统提示词预览</Text>
            <Text className={styles.metaValue}>{detail.system_prompt_preview}</Text>
          </View>
        </View>
      </SectionCard>

      <SectionCard title='管理操作' subtitle='管理员可调整 owner 或旋转设备 token'>
        <View className={styles.actionGroup}>
          {profile?.role === 'admin' ? <Button className={styles.primaryButton} onClick={handleAssignOwner}>分配 owner</Button> : null}
          {profile?.role === 'admin' ? <Button className={styles.secondaryButton} onClick={handleRotateToken}>重置 Token</Button> : null}
          <Button className={styles.secondaryButton} onClick={() => Taro.navigateTo({ url: '/pages/motions/index' })}>查看动作</Button>
        </View>
      </SectionCard>
    </View>
  );
}
