export default defineAppConfig({
  pages: [
    'pages/home/index',
    'pages/login/index',
    'pages/devices/index',
    'pages/device-detail/index',
    'pages/motions/index',
    'pages/motion-editor/index',
    'pages/profile/index'
  ],
  window: {
    backgroundTextStyle: 'light',
    navigationBarBackgroundColor: '#eef4ff',
    navigationBarTitleText: 'Volly 控制台',
    navigationBarTextStyle: 'black'
  },
  tabBar: {
    color: '#6b778c',
    selectedColor: '#2b6cff',
    backgroundColor: '#ffffff',
    borderStyle: 'black',
    list: [
      {
        pagePath: 'pages/home/index',
        text: '概览'
      },
      {
        pagePath: 'pages/devices/index',
        text: '设备'
      },
      {
        pagePath: 'pages/motions/index',
        text: '动作'
      },
      {
        pagePath: 'pages/profile/index',
        text: '我的'
      }
    ]
  }
})
