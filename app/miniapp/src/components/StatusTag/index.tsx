import React from 'react';
import classNames from 'classnames';
import { Text } from '@tarojs/components';
import styles from './index.module.scss';

interface StatusTagProps {
  tone?: 'primary' | 'success' | 'warning' | 'neutral';
  text: string;
}

export default function StatusTag({ tone = 'neutral', text }: StatusTagProps) {
  return (
    <Text className={classNames(styles.tag, styles[tone])}>{text}</Text>
  );
}
