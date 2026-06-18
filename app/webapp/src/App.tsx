import { useEffect, useMemo, useState } from 'react';
import './App.css';
import {
  demoAccounts,
  deleteMotion,
  fetchAssignableUsers,
  fetchCurrentUser,
  fetchDashboard,
  fetchDeviceDetail,
  fetchDevices,
  fetchMotions,
  login,
  logout,
  rotateDeviceToken,
  saveMotion,
  syncMotion,
  updateDeviceConfig,
  updateDeviceOwner,
} from './services/appApi';
import {
  clearAccessToken,
  clearStoredProfile,
  getAccessToken,
  getStoredProfile,
  setAccessToken,
  setStoredProfile,
} from './services/storage';
import type {
  DashboardPayload,
  DeviceConfigUpdateInput,
  DeviceDetail,
  DeviceSummary,
  MotionItem,
  MotionSaveInput,
  UserListResponseItem,
  UserProfile,
} from './types/app';

type TabKey = 'overview' | 'devices' | 'motions' | 'account';
type DeviceEditMode = 'readonly' | 'basic' | 'advanced';

interface DeviceFormState {
  device_name: string;
  group: string;
  system_prompt: string;
  llm_provider: string;
  llm_model: string;
  llm_temperature: number;
  llm_max_tokens: number;
  tts_provider: string;
  tts_voice_id: string;
  tts_speed: number;
  asr_provider: string;
  asr_language: string;
  memory_max_turns: number;
  memory_persist_interval_sec: number;
  content_filter_enabled: boolean;
  content_filter_max_response_length: number;
  content_filter_keywords: string;
}

const defaultMotionJson = JSON.stringify([
  { channel: 1, angle: 30, duration_ms: 300, easing: 'ease-in' },
  { channel: 1, angle: 90, duration_ms: 500, easing: 'ease-out' },
], null, 2);

const brandIcon = `${import.meta.env.BASE_URL}brand-mark-icon.svg`;

const defaultDeviceDetailConfig = {
  llm_config: {
    provider: '',
    model: '',
    temperature: 0.7,
    max_tokens: 512,
  },
  tts_config: {
    provider: '',
    voice_id: '',
    speed: 1,
  },
  asr_config: {
    provider: '',
    language: 'zh',
  },
  memory_config: {
    max_turns: 20,
    persist_interval_sec: 300,
  },
  content_filter: {
    enabled: true,
    max_response_length: 200,
    block_keywords: [] as string[],
  },
};

const normalizeDeviceDetail = (detail: DeviceDetail): DeviceDetail => ({
  ...detail,
  device_name: detail.device_name || '',
  system_prompt: detail.system_prompt || '',
  llm_config: {
    ...defaultDeviceDetailConfig.llm_config,
    ...(detail.llm_config || {}),
  },
  tts_config: {
    ...defaultDeviceDetailConfig.tts_config,
    ...(detail.tts_config || {}),
  },
  asr_config: {
    ...defaultDeviceDetailConfig.asr_config,
    ...(detail.asr_config || {}),
  },
  memory_config: {
    ...defaultDeviceDetailConfig.memory_config,
    ...(detail.memory_config || {}),
  },
  content_filter: {
    ...defaultDeviceDetailConfig.content_filter,
    ...(detail.content_filter || {}),
    block_keywords: detail.content_filter?.block_keywords || [],
  },
  system_prompt_preview: detail.system_prompt_preview || detail.system_prompt || '',
  accessible_actions: detail.accessible_actions || [],
});

const emptyDeviceForm = (): DeviceFormState => ({
  device_name: '',
  group: 'stable',
  system_prompt: '',
  llm_provider: '',
  llm_model: '',
  llm_temperature: 0.7,
  llm_max_tokens: 512,
  tts_provider: '',
  tts_voice_id: '',
  tts_speed: 1,
  asr_provider: '',
  asr_language: 'zh',
  memory_max_turns: 20,
  memory_persist_interval_sec: 300,
  content_filter_enabled: true,
  content_filter_max_response_length: 200,
  content_filter_keywords: '',
});

const buildDeviceForm = (detail: DeviceDetail): DeviceFormState => ({
  device_name: detail.device_name || '',
  group: detail.group || 'stable',
  system_prompt: detail.system_prompt || '',
  llm_provider: detail.llm_config?.provider || '',
  llm_model: detail.llm_config?.model || '',
  llm_temperature: detail.llm_config?.temperature ?? 0.7,
  llm_max_tokens: detail.llm_config?.max_tokens ?? 512,
  tts_provider: detail.tts_config?.provider || '',
  tts_voice_id: detail.tts_config?.voice_id || '',
  tts_speed: detail.tts_config?.speed ?? 1,
  asr_provider: detail.asr_config?.provider || '',
  asr_language: detail.asr_config?.language || 'zh',
  memory_max_turns: detail.memory_config?.max_turns ?? 20,
  memory_persist_interval_sec: detail.memory_config?.persist_interval_sec ?? 300,
  content_filter_enabled: detail.content_filter?.enabled ?? true,
  content_filter_max_response_length: detail.content_filter?.max_response_length ?? 200,
  content_filter_keywords: (detail.content_filter?.block_keywords || []).join(', '),
});

const getLoginErrorMessage = (error: unknown) => {
  const message = error instanceof Error ? error.message : '登录失败';
  const normalized = message.toLowerCase();
  if (
    normalized.includes('账号') ||
    normalized.includes('密码') ||
    normalized.includes('credential') ||
    normalized.includes('unauthorized') ||
    normalized.includes('401')
  ) {
    return '账号或密码不正确';
  }
  return message;
};

function App() {
  const [profile, setProfile] = useState<UserProfile | null>(getStoredProfile());
  const [accessToken, setAccessTokenState] = useState<string>(getAccessToken());
  const [tab, setTab] = useState<TabKey>('overview');
  const [dashboard, setDashboard] = useState<DashboardPayload | null>(null);
  const [devices, setDevices] = useState<DeviceSummary[]>([]);
  const [motions, setMotions] = useState<MotionItem[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('');
  const [selectedDeviceDetail, setSelectedDeviceDetail] = useState<DeviceDetail | null>(null);
  const [deviceForm, setDeviceForm] = useState<DeviceFormState>(emptyDeviceForm());
  const [assignableUsers, setAssignableUsers] = useState<UserListResponseItem[]>([]);
  const [loginForm, setLoginForm] = useState({ username: '', password: '' });
  const [motionForm, setMotionForm] = useState({ id: '' as string | number, name: '', description: '', keyframesText: defaultMotionJson, deviceIds: [] as string[] });
  const [message, setMessage] = useState<string>('');
  const isAdmin = profile?.role === 'admin';

  const visibleDeviceCount = devices.length;

  const showMessage = (text: string) => {
    setMessage(text);
    window.setTimeout(() => setMessage(''), 2600);
  };

  const applySession = (nextAccessToken: string, nextProfile: UserProfile) => {
    setAccessToken(nextAccessToken);
    setStoredProfile(nextProfile);
    setAccessTokenState(nextAccessToken);
    setProfile(nextProfile);
  };

  const resetSession = () => {
    clearAccessToken();
    clearStoredProfile();
    setAccessTokenState('');
    setProfile(null);
    setDashboard(null);
    setDevices([]);
    setMotions([]);
    setSelectedDeviceId('');
    setSelectedDeviceDetail(null);
    setDeviceForm(emptyDeviceForm());
  };

  const reloadAll = async () => {
    const [dashboardResult, devicesResult, motionsResult] = await Promise.all([
      fetchDashboard(),
      fetchDevices(),
      fetchMotions(),
    ]);
    setDashboard(dashboardResult);
    setDevices(devicesResult);
    setMotions(motionsResult);
    if (!selectedDeviceId && devicesResult[0]) {
      setSelectedDeviceId(devicesResult[0].device_id);
    }
  };

  useEffect(() => {
    if (!accessToken) {
      return;
    }
    fetchCurrentUser()
      .then((result) => {
        setProfile(result);
        setStoredProfile(result);
        return reloadAll();
      })
      .catch((error) => {
        console.error('[WebApp] hydrate failed', error);
        resetSession();
      });
  }, []);

  useEffect(() => {
    if (!accessToken || !selectedDeviceId) {
      return;
    }
    fetchDeviceDetail(selectedDeviceId)
      .then((detail) => setSelectedDeviceDetail(normalizeDeviceDetail(detail)))
      .catch((error) => {
        console.error('[WebApp] load device detail failed', error);
      });
  }, [accessToken, selectedDeviceId]);

  useEffect(() => {
    if (!selectedDeviceDetail) {
      setDeviceForm(emptyDeviceForm());
      return;
    }
    setDeviceForm(buildDeviceForm(selectedDeviceDetail));
  }, [selectedDeviceDetail]);

  useEffect(() => {
    if (!accessToken || !isAdmin) {
      return;
    }
    fetchAssignableUsers()
      .then((items) => setAssignableUsers(items.filter((item) => item.role === 'user')))
      .catch((error) => console.error('[WebApp] load assignable users failed', error));
  }, [accessToken, isAdmin]);

  const handleLogin = async (username = loginForm.username, password = loginForm.password) => {
    try {
      const result = await login(username, password);
      applySession(result.access_token, result.user);
      await reloadAll();
      showMessage(result.source === 'api' ? '网页登录成功' : '已切换到 Mock 网页模式');
    } catch (error) {
      console.error('[WebApp] login failed', error);
      showMessage(getLoginErrorMessage(error));
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
    } catch (error) {
      console.error('[WebApp] logout failed', error);
    } finally {
      resetSession();
      showMessage('已退出登录');
    }
  };

  const filteredDevices = useMemo(() => devices, [devices]);
  const canUpdateDeviceConfig = selectedDeviceDetail?.accessible_actions.includes('update_config') ?? false;
  const canUpdateOwner = selectedDeviceDetail?.accessible_actions.includes('update_owner') ?? false;
  const canRotateToken = selectedDeviceDetail?.accessible_actions.includes('rotate_token') ?? false;
  const deviceEditMode: DeviceEditMode = canUpdateDeviceConfig ? (isAdmin ? 'advanced' : 'basic') : 'readonly';

  const startCreateMotion = () => {
    setMotionForm({ id: '', name: '', description: '', keyframesText: defaultMotionJson, deviceIds: [] });
  };

  const startEditMotion = (motion: MotionItem) => {
    setMotionForm({
      id: motion.id,
      name: motion.name,
      description: motion.description,
      keyframesText: JSON.stringify(motion.keyframes, null, 2),
      deviceIds: motion.bound_device_ids,
    });
  };

  const submitMotion = async () => {
    try {
      const payload: MotionSaveInput = {
        name: motionForm.name.trim(),
        description: motionForm.description.trim(),
        keyframes: JSON.parse(motionForm.keyframesText),
        device_ids: motionForm.deviceIds,
      };
      if (!payload.name) {
        showMessage('请输入动作名称');
        return;
      }
      await saveMotion(motionForm.id === '' ? null : Number(motionForm.id), payload);
      await reloadAll();
      startCreateMotion();
      showMessage('动作已保存');
    } catch (error) {
      console.error('[WebApp] save motion failed', error);
      showMessage(error instanceof Error ? error.message : '动作保存失败');
    }
  };

  const removeMotion = async (motionId: number) => {
    if (!window.confirm('确认删除这个动作吗？')) {
      return;
    }
    try {
      await deleteMotion(motionId);
      await reloadAll();
      showMessage('动作已删除');
    } catch (error) {
      console.error('[WebApp] delete motion failed', error);
      showMessage('删除失败');
    }
  };

  const runSyncMotion = async (motionId: number) => {
    try {
      const result = await syncMotion(motionId);
      const synced = result.results.filter((item) => item.status === 'synced').length;
      showMessage(`已同步 ${synced} 台设备`);
    } catch (error) {
      console.error('[WebApp] sync motion failed', error);
      showMessage('同步失败');
    }
  };

  const assignOwner = async () => {
    if (!selectedDeviceDetail) {
      return;
    }
    const picked = window.prompt(
      `请输入 owner_user_id，留空表示清空。可选：${assignableUsers.map((item) => item.user_id).join(', ')}`,
      selectedDeviceDetail.owner_user_id || '',
    );
    if (picked === null) {
      return;
    }
    try {
      const updated = await updateDeviceOwner(selectedDeviceDetail.device_id, picked.trim() || null);
      const normalized = normalizeDeviceDetail(updated);
      setSelectedDeviceDetail(normalized);
      setDeviceForm(buildDeviceForm(normalized));
      await reloadAll();
      showMessage('设备归属已更新');
    } catch (error) {
      console.error('[WebApp] assign owner failed', error);
      showMessage(error instanceof Error ? error.message : '归属更新失败');
    }
  };

  const renewToken = async () => {
    if (!selectedDeviceDetail) {
      return;
    }
    try {
      const result = await rotateDeviceToken(selectedDeviceDetail.device_id);
      window.alert(`新 Token:
${result.new_token}`);
    } catch (error) {
      console.error('[WebApp] rotate token failed', error);
      showMessage('Token 重置失败');
    }
  };

  const submitDeviceConfig = async () => {
    if (!selectedDeviceDetail) {
      return;
    }
    if (!canUpdateDeviceConfig) {
      showMessage('当前账号暂无设备配置编辑权限');
      return;
    }

    const payload: DeviceConfigUpdateInput = {
      device_name: deviceForm.device_name.trim(),
      system_prompt: deviceForm.system_prompt.trim(),
    };

    if (!payload.device_name) {
      showMessage('请输入设备名称');
      return;
    }
    if (!payload.system_prompt) {
      showMessage('请输入系统提示词');
      return;
    }

    if (deviceEditMode === 'advanced') {
      payload.group = deviceForm.group;
      payload.llm_config = {
        provider: deviceForm.llm_provider.trim(),
        model: deviceForm.llm_model.trim(),
        temperature: deviceForm.llm_temperature,
        max_tokens: deviceForm.llm_max_tokens,
      };
      payload.tts_config = {
        provider: deviceForm.tts_provider.trim(),
        voice_id: deviceForm.tts_voice_id.trim(),
        speed: deviceForm.tts_speed,
      };
      payload.asr_config = {
        provider: deviceForm.asr_provider.trim(),
        language: deviceForm.asr_language.trim(),
      };
      payload.memory_config = {
        max_turns: deviceForm.memory_max_turns,
        persist_interval_sec: deviceForm.memory_persist_interval_sec,
      };
      payload.content_filter = {
        enabled: deviceForm.content_filter_enabled,
        max_response_length: deviceForm.content_filter_max_response_length,
        block_keywords: deviceForm.content_filter_keywords
          .split(/[\n,，]/)
          .map((item) => item.trim())
          .filter(Boolean),
      };
    }

    try {
      const updated = await updateDeviceConfig(selectedDeviceDetail.device_id, payload);
      const normalized = normalizeDeviceDetail(updated);
      setSelectedDeviceDetail(normalized);
      setDeviceForm(buildDeviceForm(normalized));
      await reloadAll();
      showMessage('设备配置已保存');
    } catch (error) {
      console.error('[WebApp] update device config failed', error);
      showMessage(error instanceof Error ? error.message : '设备配置保存失败');
    }
  };

  const resetDeviceForm = () => {
    if (!selectedDeviceDetail) {
      setDeviceForm(emptyDeviceForm());
      return;
    }
    setDeviceForm(buildDeviceForm(selectedDeviceDetail));
    showMessage('已恢复当前设备配置');
  };

  if (!profile) {
    return (
      <div className="login-shell">
        <div className="login-card">
          <div className="login-header">
            <img className="brand-logo login-brand-logo" src={brandIcon} alt="灵动芯界" />
            <div className="login-copy">
              <h1>灵动芯界</h1>
              <p>请输入账号信息</p>
            </div>
          </div>

          <div className="form-stack login-form">
            <label>
              <span>账号</span>
              <input value={loginForm.username} onChange={(event) => setLoginForm((prev) => ({ ...prev, username: event.target.value }))} />
            </label>
            <label>
              <span>密码</span>
              <input type="password" value={loginForm.password} onChange={(event) => setLoginForm((prev) => ({ ...prev, password: event.target.value }))} />
            </label>
          </div>

          <div className="button-row login-actions">
            <button
              className="primary full"
              onClick={() => handleLogin()}
              disabled={!loginForm.username.trim() || !loginForm.password}
            >
              确定
            </button>
          </div>
          {message ? <div className="toast inline">{message}</div> : null}
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-block">
          <img className="brand-logo small" src={brandIcon} alt="灵动芯界" />
        </div>
        <nav className="nav-list">
          {[
            ['overview', '概览'],
            ['devices', '设备'],
            ['motions', '动作'],
            ['account', '账号'],
          ].map(([key, label]) => (
            <button key={key} className={tab === key ? 'nav-item active' : 'nav-item'} onClick={() => setTab(key as TabKey)}>
              {label}
            </button>
          ))}
        </nav>
        <button className="secondary full" onClick={handleLogout}>退出登录</button>
      </aside>

      <main className="content">
        <header className="page-header">
          <div>
            <h1>{tab === 'overview' ? '控制台概览' : tab === 'devices' ? '设备管理' : tab === 'motions' ? '动作编排' : '账号设置'}</h1>
          </div>
          <button className="secondary" onClick={() => void reloadAll()}>刷新数据</button>
        </header>

        {tab === 'overview' ? (
          <section className="page-grid">
            <div className="hero-card card">
              <div>
                <h3>{profile.display_name}，欢迎回来</h3>
                <p>当前账号设备范围：{profile.device_scope === 'all' ? '全部设备' : '仅 owner 名下设备'}。网页端更适合做设备参数配置和批量管理。</p>
              </div>
              <div className="stats-grid compact">
                <article className="stat-card">
                  <span>可见设备</span>
                  <strong>{dashboard?.stats.visible_device_total ?? visibleDeviceCount}</strong>
                </article>
                <article className="stat-card">
                  <span>在线设备</span>
                  <strong>{dashboard?.stats.online_device_total ?? 0}</strong>
                </article>
                <article className="stat-card">
                  <span>动作总数</span>
                  <strong>{dashboard?.stats.motion_total ?? motions.length}</strong>
                </article>
                <article className="stat-card">
                  <span>已归属设备</span>
                  <strong>{dashboard?.stats.owned_device_total ?? profile.owned_device_count}</strong>
                </article>
              </div>
            </div>
            <div className="card">
              <h3>快捷入口</h3>
              <div className="button-row">
                <button className="secondary" onClick={() => setTab('devices')}>设备总览</button>
                <button className="secondary" onClick={() => setTab('motions')}>动作编排</button>
                <button className="secondary" onClick={() => setTab('account')}>账号权限</button>
              </div>
            </div>
            <div className="card">
              <h3>权限提示</h3>
              <ul className="simple-list">
                {(dashboard?.capability_hints || []).map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
            <div className="card">
              <h3>最近设备</h3>
              <div className="list-stack">
                {(dashboard?.recent_devices || []).map((device) => (
                  <button key={device.device_id} className="list-row button-like" onClick={() => { setTab('devices'); setSelectedDeviceId(device.device_id); }}>
                    <div>
                      <strong>{device.device_id}</strong>
                      <span>{device.owner_display_name || '未分配 owner'} / {device.llm_provider}</span>
                    </div>
                    <span className={device.online ? 'status success' : 'status warning'}>{device.online ? '在线' : '离线'}</span>
                  </button>
                ))}
              </div>
            </div>
          </section>
        ) : null}

        {tab === 'devices' ? (
          <section className="split-layout">
            <div className="card">
              <h3>设备列表</h3>
              <div className="list-stack">
                {filteredDevices.map((device) => (
                  <button key={device.device_id} className={selectedDeviceId === device.device_id ? 'list-row button-like active-row' : 'list-row button-like'} onClick={() => setSelectedDeviceId(device.device_id)}>
                    <div>
                      <strong>{device.device_id}</strong>
                      <span>owner: {device.owner_display_name || '未分配'} / {device.group}</span>
                    </div>
                    <span className={device.online ? 'status success' : 'status warning'}>{device.online ? '在线' : '离线'}</span>
                  </button>
                ))}
              </div>
            </div>
            <div className="card detail-card">
              <h3>设备详情</h3>
              {selectedDeviceDetail ? (
                <>
                  <div className="detail-grid">
                    <div><span>设备 ID</span><strong>{selectedDeviceDetail.device_id}</strong></div>
                    <div><span>当前名称</span><strong>{selectedDeviceDetail.device_name || '未命名设备'}</strong></div>
                    <div><span>Owner</span><strong>{selectedDeviceDetail.owner_display_name || '未分配 owner'}</strong></div>
                    <div><span>Provider</span><strong>{selectedDeviceDetail.llm_provider} / {selectedDeviceDetail.asr_provider} / {selectedDeviceDetail.tts_provider}</strong></div>
                    <div><span>过滤与记忆</span><strong>{selectedDeviceDetail.content_filter_enabled ? '已开启' : '已关闭'} / {selectedDeviceDetail.memory_max_turns} 轮</strong></div>
                    <div><span>可用动作</span><strong>{selectedDeviceDetail.accessible_actions.join(' / ')}</strong></div>
                    <div className="full-line"><span>系统提示词预览</span><strong>{selectedDeviceDetail.system_prompt_preview}</strong></div>
                  </div>

                  <div className="editor-panel top-gap">
                    <div className="section-title">
                      <h3>设备配置编辑</h3>
                      <span className="status neutral">
                        {deviceEditMode === 'advanced' ? '管理员全量编辑' : deviceEditMode === 'basic' ? '普通用户有限编辑' : '当前只读'}
                      </span>
                    </div>

                    {deviceEditMode === 'readonly' ? (
                      <p className="helper-text">当前账号只有查看权限。管理员可修改设备名称、模型参数、语音配置、记忆策略和内容过滤等字段。</p>
                    ) : (
                      <p className="helper-text">
                        {deviceEditMode === 'advanced'
                          ? '管理员可直接提交设备 patch 配置。'
                          : '普通用户只开放基础字段编辑，其余高级配置仍由管理员维护。'}
                      </p>
                    )}

                    <div className="form-grid">
                      <label>
                        <span>设备名称</span>
                        <input
                          value={deviceForm.device_name}
                          disabled={deviceEditMode === 'readonly'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, device_name: event.target.value }))}
                        />
                      </label>

                      <label>
                        <span>分组</span>
                        <select
                          value={deviceForm.group}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, group: event.target.value }))}
                        >
                          <option value="canary">canary</option>
                          <option value="beta">beta</option>
                          <option value="stable">stable</option>
                        </select>
                      </label>

                      <label className="full-span">
                        <span>系统提示词</span>
                        <textarea
                          rows={4}
                          value={deviceForm.system_prompt}
                          disabled={deviceEditMode === 'readonly'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, system_prompt: event.target.value }))}
                        />
                      </label>

                      <label>
                        <span>LLM Provider</span>
                        <input
                          value={deviceForm.llm_provider}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, llm_provider: event.target.value }))}
                        />
                      </label>
                      <label>
                        <span>LLM Model</span>
                        <input
                          value={deviceForm.llm_model}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, llm_model: event.target.value }))}
                        />
                      </label>
                      <label>
                        <span>Temperature</span>
                        <input
                          type="number"
                          step="0.05"
                          value={deviceForm.llm_temperature}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, llm_temperature: Number(event.target.value) }))}
                        />
                      </label>
                      <label>
                        <span>Max Tokens</span>
                        <input
                          type="number"
                          value={deviceForm.llm_max_tokens}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, llm_max_tokens: Number(event.target.value) }))}
                        />
                      </label>

                      <label>
                        <span>TTS Provider</span>
                        <input
                          value={deviceForm.tts_provider}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, tts_provider: event.target.value }))}
                        />
                      </label>
                      <label>
                        <span>Voice ID</span>
                        <input
                          value={deviceForm.tts_voice_id}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, tts_voice_id: event.target.value }))}
                        />
                      </label>
                      <label>
                        <span>TTS Speed</span>
                        <input
                          type="number"
                          step="0.05"
                          value={deviceForm.tts_speed}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, tts_speed: Number(event.target.value) }))}
                        />
                      </label>
                      <label>
                        <span>ASR Language</span>
                        <input
                          value={deviceForm.asr_language}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, asr_language: event.target.value }))}
                        />
                      </label>

                      <label>
                        <span>ASR Provider</span>
                        <input
                          value={deviceForm.asr_provider}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, asr_provider: event.target.value }))}
                        />
                      </label>
                      <label>
                        <span>记忆轮数</span>
                        <input
                          type="number"
                          value={deviceForm.memory_max_turns}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, memory_max_turns: Number(event.target.value) }))}
                        />
                      </label>
                      <label>
                        <span>持久化间隔(秒)</span>
                        <input
                          type="number"
                          value={deviceForm.memory_persist_interval_sec}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, memory_persist_interval_sec: Number(event.target.value) }))}
                        />
                      </label>
                      <label>
                        <span>最大回复长度</span>
                        <input
                          type="number"
                          value={deviceForm.content_filter_max_response_length}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, content_filter_max_response_length: Number(event.target.value) }))}
                        />
                      </label>

                      <label className="checkbox-field">
                        <span>内容过滤</span>
                        <input
                          type="checkbox"
                          checked={deviceForm.content_filter_enabled}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, content_filter_enabled: event.target.checked }))}
                        />
                      </label>

                      <label className="full-span">
                        <span>屏蔽关键词</span>
                        <textarea
                          rows={3}
                          value={deviceForm.content_filter_keywords}
                          disabled={deviceEditMode !== 'advanced'}
                          onChange={(event) => setDeviceForm((prev) => ({ ...prev, content_filter_keywords: event.target.value }))}
                          placeholder="支持逗号或换行分隔"
                        />
                      </label>
                    </div>

                    <div className="button-row top-gap">
                      {canUpdateDeviceConfig ? <button className="primary" onClick={() => void submitDeviceConfig()}>保存配置</button> : null}
                      {selectedDeviceDetail ? <button className="secondary" onClick={resetDeviceForm}>恢复当前值</button> : null}
                      {canUpdateOwner ? <button className="secondary" onClick={() => void assignOwner()}>分配 owner</button> : null}
                      {canRotateToken ? <button className="secondary" onClick={() => void renewToken()}>重置 Token</button> : null}
                    </div>
                  </div>
                </>
              ) : <p>请选择左侧设备。</p>}
            </div>
          </section>
        ) : null}

        {tab === 'motions' ? (
          <section className="split-layout motion-layout">
            <div className="card">
              <div className="section-title">
                <h3>动作列表</h3>
                {isAdmin ? <button className="secondary" onClick={startCreateMotion}>新建动作</button> : null}
              </div>
              <div className="list-stack">
                {motions.map((motion) => (
                  <div key={motion.id} className="motion-item">
                    <div>
                      <strong>{motion.name}</strong>
                      <span>{motion.description || '暂无描述'}</span>
                    </div>
                    <div className="button-row wrap">
                      <span className="status neutral">绑定 {motion.total_bound_devices} 台</span>
                      <button className="secondary small" onClick={() => void runSyncMotion(motion.id)}>同步</button>
                      {isAdmin ? <button className="secondary small" onClick={() => startEditMotion(motion)}>编辑</button> : null}
                      {isAdmin ? <button className="danger small" onClick={() => void removeMotion(motion.id)}>删除</button> : null}
                    </div>
                  </div>
                ))}
              </div>
            </div>
            <div className="card detail-card">
              <h3>{motionForm.id === '' ? '新建动作' : `编辑动作 #${motionForm.id}`}</h3>
              {isAdmin ? (
                <div className="form-stack">
                  <label>
                    <span>动作名称</span>
                    <input value={motionForm.name} onChange={(event) => setMotionForm((prev) => ({ ...prev, name: event.target.value }))} placeholder="例如 hello_wave" />
                  </label>
                  <label>
                    <span>描述</span>
                    <input value={motionForm.description} onChange={(event) => setMotionForm((prev) => ({ ...prev, description: event.target.value }))} placeholder="描述适合什么场景" />
                  </label>
                  <label>
                    <span>关键帧 JSON</span>
                    <textarea rows={10} value={motionForm.keyframesText} onChange={(event) => setMotionForm((prev) => ({ ...prev, keyframesText: event.target.value }))} />
                  </label>
                  <div>
                    <span className="label-title">绑定设备</span>
                    <div className="chip-grid">
                      {devices.map((device) => {
                        const active = motionForm.deviceIds.includes(device.device_id);
                        return (
                          <button
                            key={device.device_id}
                            className={active ? 'chip active-chip' : 'chip'}
                            onClick={() => setMotionForm((prev) => ({
                              ...prev,
                              deviceIds: active ? prev.deviceIds.filter((item) => item !== device.device_id) : [...prev.deviceIds, device.device_id],
                            }))}
                          >
                            {device.device_id}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <div className="button-row">
                    <button className="primary" onClick={() => void submitMotion()}>保存动作</button>
                    <button className="secondary" onClick={startCreateMotion}>清空表单</button>
                  </div>
                </div>
              ) : (
                <p>普通用户当前只保留查看和同步权限，动作编辑仍限定管理员。</p>
              )}
            </div>
          </section>
        ) : null}

        {tab === 'account' ? (
          <section className="page-grid single-column">
            <div className="card">
              <h3>账号信息</h3>
              <div className="detail-grid">
                <div><span>显示名</span><strong>{profile.display_name}</strong></div>
                <div><span>用户名</span><strong>{profile.username}</strong></div>
                <div><span>角色</span><strong>{profile.role === 'admin' ? '管理员' : '普通用户'}</strong></div>
                <div><span>设备范围</span><strong>{profile.device_scope === 'all' ? '全部设备' : '仅 owner 名下设备'}</strong></div>
                <div><span>已归属设备</span><strong>{profile.owned_device_count}</strong></div>
                <div><span>微信绑定</span><strong>{profile.wechat_openid_bound ? '已绑定' : '待接入'}</strong></div>
              </div>
            </div>
            <div className="card">
              <h3>演示账号</h3>
              <div className="list-stack">
                {demoAccounts.map((account) => (
                  <div key={account.username} className="list-row plain-row">
                    <div>
                      <strong>{account.role}</strong>
                      <span>{account.username}</span>
                    </div>
                    <span>{account.password}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>
        ) : null}
      </main>
      {message ? <div className="toast">{message}</div> : null}
    </div>
  );
}

export default App;
