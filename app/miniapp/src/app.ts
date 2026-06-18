import React, { PropsWithChildren, useEffect } from 'react';
import { useDidHide, useDidShow } from '@tarojs/taro';
import { useAuthStore } from '@/store/auth';
import './app.scss';

function App(props: PropsWithChildren) {
  const hydrate = useAuthStore((state) => state.hydrate);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  useDidShow(() => {
    console.info('[App] show');
  });

  useDidHide(() => {
    console.info('[App] hide');
  });

  return props.children;
}

export default App;
