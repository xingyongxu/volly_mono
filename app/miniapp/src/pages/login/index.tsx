import React, { useState } from 'react';
import Taro from '@tarojs/taro';
import { View, Text, Input, Button } from '@tarojs/components';
import { login } from '@/services/auth';
import { useAuthStore } from '@/store/auth';
import styles from './index.module.scss';

export default function LoginPage() {
  const setSession = useAuthStore((state) => state.setSession);
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('admin123');
  const [loading, setLoading] = useState(false);

  const handleLogin = async (nextUsername = username, nextPassword = password) => {
    setLoading(true);
    try {
      const result = await login(nextUsername, nextPassword);
      setSession(result.access_token, result.user);
      Taro.showToast({ title: result.source === 'api' ? '登录成功' : '已使用 Mock 登录', icon: 'success' });
      Taro.switchTab({ url: '/pages/home/index' });
    } catch (error) {
      console.error('[Login] failed', error);
      Taro.showToast({ title: error instanceof Error ? error.message : '登录失败', icon: 'none' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <View className={styles.page}>
      <View className={styles.hero}>
        <Text className={styles.title}>Volly</Text>
        <Text className={styles.subtitle}>管理员先支持全部设备与 motions 管理，普通用户登录与 owner 权限已预留。</Text>
      </View>

      <View className={styles.formCard}>
        <View className={styles.field}>
          <Text className={styles.label}>账号</Text>
          <Input className={styles.input} value={username} onInput={(event) => setUsername(event.detail.value)} placeholder='请输入账号' />
        </View>
        <View className={styles.field}>
          <Text className={styles.label}>密码</Text>
          <Input className={styles.input} password value={password} onInput={(event) => setPassword(event.detail.value)} placeholder='请输入密码' />
        </View>
        <Button className={styles.primaryButton} loading={loading} onClick={() => handleLogin()}>
          登录控制台
        </Button>
        <Button className={styles.secondaryButton} onClick={() => {
          setUsername('admin');
          setPassword('admin123');
          handleLogin('admin', 'admin123');
        }}>
          管理员演示登录
        </Button>
        <Button className={styles.secondaryButton} onClick={() => {
          setUsername('user_demo');
          setPassword('user123');
          handleLogin('user_demo', 'user123');
        }}>
          普通用户演示登录
        </Button>
      </View>
    </View>
  );
}
