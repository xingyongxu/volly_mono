import React, { useCallback, useState } from 'react';
import Taro, { useDidShow, usePullDownRefresh } from '@tarojs/taro';
import { View, Text, Button } from '@tarojs/components';
import EmptyState from '@/components/EmptyState';
import PageHeader from '@/components/PageHeader';
import StatusTag from '@/components/StatusTag';
import { deleteMotion, fetchMotions, syncMotion } from '@/services/motions';
import { useAuthStore } from '@/store/auth';
import type { MotionItem } from '@/types/app';
import styles from './index.module.scss';

export default function MotionsPage() {
  const profile = useAuthStore((state) => state.profile);
  const [motions, setMotions] = useState<MotionItem[]>([]);

  const loadMotions = useCallback(async () => {
    try {
      const result = await fetchMotions();
      setMotions(result);
    } catch (error) {
      console.error('[Motions] load failed', error);
      Taro.showToast({ title: '动作加载失败', icon: 'none' });
    } finally {
      Taro.stopPullDownRefresh();
    }
  }, []);

  useDidShow(() => {
    loadMotions();
  });

  usePullDownRefresh(() => {
    loadMotions();
  });

  const handleSync = async (motionId: number) => {
    try {
      const result = await syncMotion(motionId);
      const successCount = result.results.filter((item) => item.status === 'synced').length;
      Taro.showToast({ title: `已同步 ${successCount} 台`, icon: 'none' });
    } catch (error) {
      console.error('[Motions] sync failed', error);
      Taro.showToast({ title: '同步失败', icon: 'none' });
    }
  };

  const handleDelete = async (motionId: number) => {
    const modal = await Taro.showModal({ title: '删除动作', content: '确认删除这个 motion 吗？' });
    if (!modal.confirm) {
      return;
    }
    try {
      await deleteMotion(motionId);
      await loadMotions();
      Taro.showToast({ title: '已删除', icon: 'success' });
    } catch (error) {
      console.error('[Motions] delete failed', error);
      Taro.showToast({ title: '删除失败', icon: 'none' });
    }
  };

  return (
    <View className={styles.page}>
      <PageHeader title='动作编排' subtitle='管理员可完整编辑 motions；普通用户当前以查看和同步自己设备上的绑定动作为主。' />

      {profile?.role === 'admin' ? (
        <View className={styles.topBar}>
          <Button className={styles.createButton} onClick={() => Taro.navigateTo({ url: '/pages/motion-editor/index' })}>新建动作</Button>
        </View>
      ) : null}

      <View className={styles.motionList}>
        {motions.length ? motions.map((motion) => (
          <View className={styles.motionCard} key={motion.id}>
            <Text className={styles.motionName}>{motion.name}</Text>
            <Text className={styles.motionDesc}>{motion.description || '暂无描述'}</Text>
            <View className={styles.motionMeta}>
              <StatusTag tone='primary' text={`绑定 ${motion.total_bound_devices} 台`} />
              <StatusTag tone='neutral' text={`可见 ${motion.bound_device_ids.length} 台`} />
            </View>
            <View className={styles.actionRow}>
              <Button className={styles.syncButton} onClick={() => handleSync(motion.id)}>同步动作</Button>
              {profile?.role === 'admin' ? <Button className={styles.editButton} onClick={() => Taro.navigateTo({ url: `/pages/motion-editor/index?motion_id=${motion.id}` })}>编辑</Button> : null}
              {profile?.role === 'admin' ? <Button className={styles.deleteButton} onClick={() => handleDelete(motion.id)}>删除</Button> : null}
            </View>
          </View>
        )) : <EmptyState title='暂无动作数据' description='先创建一个 motion，并为它绑定设备。' />}
      </View>
    </View>
  );
}
