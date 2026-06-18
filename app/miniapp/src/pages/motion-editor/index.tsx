import React, { useCallback, useEffect, useMemo, useState } from 'react';
import classNames from 'classnames';
import Taro from '@tarojs/taro';
import { View, Text, Input, Textarea, Button } from '@tarojs/components';
import EmptyState from '@/components/EmptyState';
import PageHeader from '@/components/PageHeader';
import SectionCard from '@/components/SectionCard';
import { fetchDevices } from '@/services/devices';
import { fetchMotionDetail, saveMotion } from '@/services/motions';
import { useAuthStore } from '@/store/auth';
import type { DeviceSummary, MotionSaveInput } from '@/types/app';
import styles from './index.module.scss';

const defaultKeyframesText = JSON.stringify([
  { channel: 1, angle: 30, duration_ms: 300, easing: 'ease-in' },
  { channel: 1, angle: 90, duration_ms: 500, easing: 'ease-out' }
], null, 2);

export default function MotionEditorPage() {
  const profile = useAuthStore((state) => state.profile);
  const initialized = useAuthStore((state) => state.initialized);
  const motionId = useMemo(() => {
    const raw = Taro.getCurrentInstance().router?.params?.motion_id;
    return raw ? Number(raw) : null;
  }, []);
  const [devices, setDevices] = useState<DeviceSummary[]>([]);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [keyframesText, setKeyframesText] = useState(defaultKeyframesText);
  const [selectedDeviceIds, setSelectedDeviceIds] = useState<string[]>([]);

  const loadEditorData = useCallback(async () => {
    try {
      const deviceList = await fetchDevices();
      setDevices(deviceList);
      if (motionId !== null) {
        const detail = await fetchMotionDetail(motionId);
        setName(detail.name);
        setDescription(detail.description);
        setKeyframesText(JSON.stringify(detail.keyframes, null, 2));
        setSelectedDeviceIds(detail.bound_device_ids);
      }
    } catch (error) {
      console.error('[MotionEditor] load failed', error);
      Taro.showToast({ title: '动作数据加载失败', icon: 'none' });
    }
  }, [motionId]);

  useEffect(() => {
    if (!initialized) {
      return;
    }
    if (profile?.role !== 'admin') {
      Taro.showToast({ title: '仅管理员可编辑动作', icon: 'none' });
      Taro.navigateBack();
      return;
    }
    loadEditorData();
  }, [initialized, loadEditorData, profile?.role]);

  const toggleDevice = (deviceId: string) => {
    setSelectedDeviceIds((current) => current.includes(deviceId)
      ? current.filter((item) => item !== deviceId)
      : [...current, deviceId]);
  };

  const handleSubmit = async () => {
    let payload: MotionSaveInput;
    try {
      payload = {
        name: name.trim(),
        description: description.trim(),
        keyframes: JSON.parse(keyframesText),
        device_ids: selectedDeviceIds
      };
    } catch (error) {
      console.error('[MotionEditor] parse keyframes failed', error);
      Taro.showToast({ title: '关键帧 JSON 格式错误', icon: 'none' });
      return;
    }

    if (!payload.name) {
      Taro.showToast({ title: '请输入动作名称', icon: 'none' });
      return;
    }

    try {
      await saveMotion(motionId, payload);
      Taro.showToast({ title: '动作已保存', icon: 'success' });
      setTimeout(() => {
        Taro.navigateBack();
      }, 300);
    } catch (error) {
      console.error('[MotionEditor] save failed', error);
      Taro.showToast({ title: '保存失败', icon: 'none' });
    }
  };

  return (
    <View className={styles.page}>
      <PageHeader title={motionId === null ? '新建动作' : '编辑动作'} subtitle='关键帧使用 JSON 数组描述，设备绑定决定哪些玩偶能同步此动作。' />

      <SectionCard title='动作表单'>
        <View className={styles.field}>
          <Text className={styles.label}>动作名称</Text>
          <Input className={styles.input} value={name} onInput={(event) => setName(event.detail.value)} placeholder='例如 hello_wave' />
        </View>
        <View className={styles.field}>
          <Text className={styles.label}>描述</Text>
          <Input className={styles.input} value={description} onInput={(event) => setDescription(event.detail.value)} placeholder='描述这个动作适合什么语义场景' />
        </View>
        <View className={styles.field}>
          <Text className={styles.label}>关键帧 JSON</Text>
          <Textarea className={styles.textarea} value={keyframesText} onInput={(event) => setKeyframesText(event.detail.value)} />
        </View>
      </SectionCard>

      <SectionCard title='绑定设备' subtitle='普通用户后续会只展示自己可管理的设备，这里先由管理员完整配置'>
        {devices.length ? (
          <View className={styles.deviceGrid}>
            {devices.map((device) => (
              <Button
                key={device.device_id}
                className={classNames(styles.deviceChip, selectedDeviceIds.includes(device.device_id) && styles.deviceChipActive)}
                onClick={() => toggleDevice(device.device_id)}
              >
                {device.device_id}
              </Button>
            ))}
          </View>
        ) : <EmptyState title='暂无设备' description='没有可绑定设备时，可先回到设备页完成接入。' />}
      </SectionCard>

      <View className={styles.submitRow}>
        <Button className={styles.secondaryButton} onClick={() => Taro.navigateBack()}>取消</Button>
        <Button className={styles.primaryButton} onClick={handleSubmit}>保存动作</Button>
      </View>
    </View>
  );
}
