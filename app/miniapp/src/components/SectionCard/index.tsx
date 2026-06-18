import React from 'react';
import { View, Text } from '@tarojs/components';
import styles from './index.module.scss';

interface SectionCardProps {
  title?: string;
  subtitle?: string;
  children: React.ReactNode;
}

export default function SectionCard({ title, subtitle, children }: SectionCardProps) {
  return (
    <View className={styles.card}>
      {title ? (
        <View className={styles.header}>
          <Text className={styles.title}>{title}</Text>
          {subtitle ? <Text className={styles.subtitle}>{subtitle}</Text> : null}
        </View>
      ) : null}
      <View className={styles.body}>{children}</View>
    </View>
  );
}
