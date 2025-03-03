import {
  type FormEvent,
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useTransition,
} from 'react';

import { api } from './api';
import type {
  ChannelSummary,
  LiveEvent,
  MessageRecord,
  TelegramStatus,
} from './types';

const LANGUAGE_OPTIONS = [
  { value: 'en', label: 'English' },
  { value: 'ar', label: 'Arabic' },
  { value: 'fr', label: 'French' },
  { value: 'de', label: 'German' },
  { value: 'es', label: 'Spanish' },
  { value: 'ru', label: 'Russian' },
  { value: 'zh-CN', label: 'Chinese' },
  { value: 'ja', label: 'Japanese' },
  { value: 'ko', label: 'Korean' },
  { value: 'tr', label: 'Turkish' },
  { value: 'pt', label: 'Portuguese' },
  { value: 'hi', label: 'Hindi' },
];

type AuthStep = 'connect' | 'code' | 'password';

interface ConnectFormState {
  apiId: string;
  apiHash: string;
  sessionName: string;
  phone: string;
}

function toneForState(state: string) {
  if (state === 'ready') return 'good';
  if (state === 'error') return 'danger';
  if (state === 'awaiting_code' || state === 'awaiting_password' || state === 'awaiting_phone' || state === 'awaiting_setup') {
    return 'warn';
  }
  return 'idle';
}

function friendlyState(state: string) {
  return state.replace(/_/g, ' ');
}

function formatTimestamp(value: string) {
  if (!value) return '';
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(value));
  } catch {
    return value;
  }
}

function messageBadge(message: MessageRecord) {
  const source = (message.source_lang || 'auto').toUpperCase();
  const target = (message.target_lang || 'EN').toUpperCase();
  return message.was_translated ? `${source} → ${target}` : `${source} · original`;
}

function mergeLiveMessage(previous: MessageRecord[], incoming: MessageRecord) {
  const index = previous.findIndex((item) => item.id === incoming.id);
  if (index >= 0) {
    const next = previous.slice();
    next[index] = incoming;
    return next;
  }

  const next = [...previous, incoming];
  next.sort((a, b) => a.id - b.id);
  return next;
}

function makeErrorMessage(error: unknown) {
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}

function syncFormFromStatus(previous: ConnectFormState, status: TelegramStatus): ConnectFormState {
  return {
    apiId: status.api_id || previous.apiId,
    apiHash: status.api_hash || previous.apiHash,
    sessionName: status.session_name || previous.sessionName,
    phone: status.phone || previous.phone,
  };
}

function StatusPill({ status }: { status: TelegramStatus | null }) {
  const state = status?.state ?? 'offline';
  const tone = toneForState(state);

  return (
    <span className={`status-pill status-${tone}`}>
      {friendlyState(state)}
    </span>
  );
}

function ChannelItem({
  channel,
  active,
  onSelect,
}: {
  channel: ChannelSummary;
  active: boolean;
  onSelect: (channelId: string) => void;
}) {
  return (
    <button
      type="button"
      className={`channel-item ${active ? 'active' : ''}`}
      onClick={() => onSelect(channel.id)}
    >
      <div className="channel-item__top">
        <span className="channel-item__title">{channel.title}</span>
        <span className="channel-item__kind">{channel.kind}</span>
      </div>
      <div className="channel-item__meta">
        {channel.username ? `@${channel.username}` : 'Private channel'}
      </div>
      {channel.last_message ? (
        <p className="channel-item__preview">{channel.last_message}</p>
      ) : (
        <p className="channel-item__preview channel-item__preview--empty">No preview available</p>
      )}
    </button>
  );
}

function MessageCard({ message }: { message: MessageRecord }) {
  const original = message.original_text.trim();
  const translated = message.translated_text.trim();
  const showOriginal = message.was_translated && original && translated && original !== translated;

  return (
    <article className="message-card">
      <div className="message-card__top">
        <span className="message-card__badge">{messageBadge(message)}</span>
        <span className="message-card__time">{formatTimestamp(message.date)}</span>
      </div>
      <div className="message-card__body">
        <p className="message-card__translated">{translated || original}</p>
        {showOriginal ? (
          <p className="message-card__original">{original}</p>
        ) : null}
      </div>
      <div className="message-card__footer">
        <span>{message.channel_title}</span>
        {message.username ? <span>@{message.username}</span> : null}
      </div>
    </article>
  );
}

function App() {
  const [status, setStatus] = useState<TelegramStatus | null>(null);
  const [channels, setChannels] = useState<ChannelSummary[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState('');
  const [messages, setMessages] = useState<MessageRecord[]>([]);
  const [connectForm, setConnectForm] = useState<ConnectFormState>({
    apiId: '',
    apiHash: '',
    sessionName: 'telegram_translator',
    phone: '',
  });
  const [authStep, setAuthStep] = useState<AuthStep>('connect');
  const [authValue, setAuthValue] = useState('');
  const [targetLanguage, setTargetLanguage] = useState('en');
  const [search, setSearch] = useState('');
  const [notice, setNotice] = useState('Connecting to the local Telegram bridge...');
  const [hasMore, setHasMore] = useState(false);
  const [loadingChannels, setLoadingChannels] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [pendingLiveCount, setPendingLiveCount] = useState(0);
  const [isPending, startTransition] = useTransition();

  const deferredSearch = useDeferredValue(search);

  const feedRef = useRef<HTMLDivElement | null>(null);
  const liveSourceRef = useRef<EventSource | null>(null);
  const selectedChannelIdRef = useRef('');
  const oldestMessageIdRef = useRef<number | null>(null);
  const shouldStickToBottomRef = useRef(false);
  const prependStateRef = useRef<{ height: number; top: number } | null>(null);
  const isNearBottomRef = useRef(true);

  useEffect(() => {
    selectedChannelIdRef.current = selectedChannelId;
  }, [selectedChannelId]);

  useEffect(() => {
    let mounted = true;

    async function bootstrap() {
      try {
        const current = await api.status();
        if (!mounted) return;

        setStatus(current);
        setTargetLanguage(current.target_language || 'en');
        setConnectForm((previous) => syncFormFromStatus(previous, current));
        setNotice(current.message || 'Ready');

        if (current.state === 'awaiting_code') {
          setAuthStep('code');
        } else if (current.state === 'awaiting_password') {
          setAuthStep('password');
        } else {
          setAuthStep('connect');
        }

        if (current.authorized) {
          await loadChannels(current.selected_channel_id || '');
        }
      } catch (error) {
        if (!mounted) return;
        setNotice(makeErrorMessage(error));
      }
    }

    void bootstrap();

    return () => {
      mounted = false;
      closeLiveStream();
    };
  }, []);

  useLayoutEffect(() => {
    const container = feedRef.current;
    if (!container) return;

    if (prependStateRef.current) {
      const previous = prependStateRef.current;
      prependStateRef.current = null;
      container.scrollTop = previous.top + (container.scrollHeight - previous.height);
      return;
    }

    if (shouldStickToBottomRef.current) {
      container.scrollTop = container.scrollHeight;
      shouldStickToBottomRef.current = false;
      isNearBottomRef.current = true;
      setPendingLiveCount(0);
    }
  }, [messages, selectedChannelId]);

  async function loadChannels(preferredChannelId = '') {
    setLoadingChannels(true);
    try {
      const response = await api.channels();
      startTransition(() => {
        setChannels(response.channels);
      });
      setStatus(response.status);
      setTargetLanguage(response.status.target_language || 'en');
      setConnectForm((previous) => syncFormFromStatus(previous, response.status));
      setAuthStep(response.status.state === 'awaiting_code' ? 'code' : response.status.state === 'awaiting_password' ? 'password' : 'connect');

      const nextChannel =
        preferredChannelId ||
        response.status.selected_channel_id ||
        response.channels[0]?.id ||
        '';

      if (nextChannel) {
        await selectChannel(nextChannel, response.channels);
      } else {
        closeLiveStream();
        setSelectedChannelId('');
        setMessages([]);
        setHasMore(false);
        oldestMessageIdRef.current = null;
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
    } finally {
      setLoadingChannels(false);
    }
  }

  function closeLiveStream() {
    if (liveSourceRef.current) {
      liveSourceRef.current.close();
      liveSourceRef.current = null;
    }
  }

  function openLiveStream(channelId: string) {
    closeLiveStream();

    const source = new EventSource(api.liveUrl(channelId));
    liveSourceRef.current = source;

    const handlePayload = (event: MessageEvent<string>) => {
      try {
        const payload = JSON.parse(event.data) as LiveEvent;
        if (payload.message.channel_id !== selectedChannelIdRef.current) {
          return;
        }

        startTransition(() => {
          setMessages((previous) => mergeLiveMessage(previous, payload.message));
        });

        if (isNearBottomRef.current) {
          shouldStickToBottomRef.current = true;
        } else {
          setPendingLiveCount((count) => count + 1);
        }
      } catch (error) {
        setNotice(makeErrorMessage(error));
      }
    };

    source.addEventListener('message', handlePayload as EventListener);
    source.addEventListener('edited', handlePayload as EventListener);

    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        setNotice('Live stream closed. Reconnecting if needed.');
      }
    };
  }

  async function selectChannel(channelId: string, snapshotChannels?: ChannelSummary[]) {
    if (!channelId) return;

    setSelectedChannelId(channelId);
    selectedChannelIdRef.current = channelId;
    setPendingLiveCount(0);
    shouldStickToBottomRef.current = false;
    closeLiveStream();

    setLoadingMessages(true);
    setNotice('Loading channel history...');

    try {
      const response = await api.selectChannel(channelId);
      setStatus(response.status);
      setConnectForm((previous) => syncFormFromStatus(previous, response.status));
      setTargetLanguage(response.status.target_language || 'en');

      const currentChannels = snapshotChannels ?? channels;
      const selectedMeta = currentChannels.find((item) => item.id === response.channel.id) ?? response.channel;

      startTransition(() => {
        setMessages([]);
        setHasMore(false);
      });

      const pageSize = response.status.page_size || 30;
      const initial = await api.messages(response.channel.id, pageSize);
      startTransition(() => {
        setMessages(initial.messages);
        setHasMore(initial.has_more);
      });

      oldestMessageIdRef.current = initial.messages[0]?.id ?? null;
      setSelectedChannelId(selectedMeta.id);
      selectedChannelIdRef.current = selectedMeta.id;
      setNotice(`Viewing ${selectedMeta.title}`);
      shouldStickToBottomRef.current = true;
      openLiveStream(selectedMeta.id);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    } finally {
      setLoadingMessages(false);
    }
  }

  async function reloadCurrentChannel() {
    if (!selectedChannelIdRef.current) return;
    await selectChannel(selectedChannelIdRef.current);
  }

  async function loadOlderMessages() {
    if (loadingOlder || !hasMore || oldestMessageIdRef.current == null || !selectedChannelIdRef.current) {
      return;
    }

    setLoadingOlder(true);
    prependStateRef.current = {
      height: feedRef.current?.scrollHeight ?? 0,
      top: feedRef.current?.scrollTop ?? 0,
    };

    try {
      const response = await api.messages(
        selectedChannelIdRef.current,
        status?.page_size || 30,
        oldestMessageIdRef.current,
      );

      startTransition(() => {
        setMessages((previous) => [...response.messages, ...previous]);
        setHasMore(response.has_more);
      });

      oldestMessageIdRef.current = response.messages[0]?.id ?? oldestMessageIdRef.current;
      if (response.messages.length === 0) {
        setHasMore(false);
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
      prependStateRef.current = null;
    } finally {
      setLoadingOlder(false);
    }
  }

  function handleScroll() {
    const container = feedRef.current;
    if (!container) return;

    const distanceFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
    const nearBottom = distanceFromBottom < 80;
    isNearBottomRef.current = nearBottom;

    if (nearBottom && pendingLiveCount > 0) {
      setPendingLiveCount(0);
    }

    if (container.scrollTop < 140 && hasMore && !loadingOlder) {
      void loadOlderMessages();
    }
  }

  async function handleConnectSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice('');

    try {
      if (authStep === 'connect') {
        const apiId = Number.parseInt(connectForm.apiId, 10);
        if (Number.isNaN(apiId) || apiId < 1) {
          throw new Error('Enter a valid Telegram API ID.');
        }

        const response = await api.connect({
          api_id: apiId,
          api_hash: connectForm.apiHash.trim(),
          session_name: connectForm.sessionName.trim() || 'telegram_translator',
          phone: connectForm.phone.trim(),
        });

        setStatus(response);
        setConnectForm((previous) => syncFormFromStatus(previous, response));
        setTargetLanguage(response.target_language || 'en');

        if (response.state === 'awaiting_code') {
          setAuthStep('code');
          setAuthValue('');
          setNotice('Code sent to your Telegram app or SMS.');
          return;
        }

        if (response.state === 'awaiting_password') {
          setAuthStep('password');
          setAuthValue('');
          setNotice('Two-factor password required.');
          return;
        }

        if (response.authorized) {
          setAuthStep('connect');
          setAuthValue('');
          await loadChannels(response.selected_channel_id || '');
          return;
        }

        if (response.state === 'awaiting_phone') {
          setNotice('Enter your phone number and connect again to request a code.');
          return;
        }
      }

      if (authStep === 'code') {
        const response = await api.confirmCode({ code: authValue.trim() });
        setStatus(response);
        setConnectForm((previous) => syncFormFromStatus(previous, response));
        setTargetLanguage(response.target_language || 'en');

        if (response.state === 'awaiting_password') {
          setAuthStep('password');
          setAuthValue('');
          setNotice('Two-factor password required.');
          return;
        }

        if (response.authorized) {
          setAuthStep('connect');
          setAuthValue('');
          await loadChannels(response.selected_channel_id || '');
          return;
        }
      }

      if (authStep === 'password') {
        const response = await api.confirmPassword({ password: authValue });
        setStatus(response);
        setConnectForm((previous) => syncFormFromStatus(previous, response));
        setTargetLanguage(response.target_language || 'en');

        if (response.authorized) {
          setAuthStep('connect');
          setAuthValue('');
          await loadChannels(response.selected_channel_id || '');
          return;
        }
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleDisconnect() {
    try {
      const response = await api.disconnect();
      setStatus(response);
      setConnectForm((previous) => syncFormFromStatus(previous, response));
      setChannels([]);
      setSelectedChannelId('');
      setMessages([]);
      setHasMore(false);
      oldestMessageIdRef.current = null;
      setPendingLiveCount(0);
      setAuthStep('connect');
      setAuthValue('');
      closeLiveStream();
      setNotice(response.message || 'Disconnected.');
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleTargetLanguageChange(nextLanguage: string) {
    setTargetLanguage(nextLanguage);

    try {
      const response = await api.settings({ target_language: nextLanguage });
      setStatus((previous) => (
        previous
          ? {
              ...previous,
              target_language: response.target_language,
              page_size: response.page_size,
            }
          : previous
      ));
      setNotice(`Translation language set to ${nextLanguage}.`);

      if (selectedChannelIdRef.current) {
        await reloadCurrentChannel();
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleRefreshChannels() {
    await loadChannels(selectedChannelIdRef.current || '');
  }

  function jumpToLatest() {
    const container = feedRef.current;
    if (!container) return;

    shouldStickToBottomRef.current = true;
    setPendingLiveCount(0);
    container.scrollTop = container.scrollHeight;
    isNearBottomRef.current = true;
  }

  const selectedChannel = channels.find((channel) => channel.id === selectedChannelId) ?? null;
  const deferredSearchText = deferredSearch.trim().toLowerCase();
  const visibleChannels = deferredSearchText
    ? channels.filter((channel) => {
        const haystack = [
          channel.title,
          channel.username ?? '',
          channel.last_message ?? '',
        ]
          .join(' ')
          .toLowerCase();
        return haystack.includes(deferredSearchText);
      })
    : channels;

  const authLabel = authStep === 'code'
    ? 'Verify code'
    : authStep === 'password'
      ? 'Verify password'
      : 'Connect';

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-card panel">
          <div className="brand-card__eyebrow">
            <span className="brand-mark" />
            Localhost Telegram Translation
          </div>
          <h1>Realtime Telegram channel translation</h1>
          <p>
            Connect your Telegram account, pick a channel, and translate the feed
            as you scroll.
          </p>
          <StatusPill status={status} />
        </div>

        <section className="panel connect-card">
          <div className="panel__header">
            <div>
              <h2>Telegram access</h2>
              <p>Saved locally in your browser session and Telegram session file.</p>
            </div>
            <button
              type="button"
              className="ghost-button"
              onClick={handleRefreshChannels}
              disabled={!status?.authorized || loadingChannels}
            >
              Refresh
            </button>
          </div>

          <form className="connect-form" onSubmit={handleConnectSubmit}>
            {authStep === 'connect' ? (
              <>
                <label>
                  <span>API ID</span>
                  <input
                    type="number"
                    value={connectForm.apiId}
                    onChange={(event) => setConnectForm((previous) => ({
                      ...previous,
                      apiId: event.target.value,
                    }))}
                    placeholder="123456"
                  />
                </label>
                <label>
                  <span>API hash</span>
                  <input
                    type="text"
                    value={connectForm.apiHash}
                    onChange={(event) => setConnectForm((previous) => ({
                      ...previous,
                      apiHash: event.target.value,
                    }))}
                    placeholder="0123456789abcdef..."
                  />
                </label>
                <label>
                  <span>Session name</span>
                  <input
                    type="text"
                    value={connectForm.sessionName}
                    onChange={(event) => setConnectForm((previous) => ({
                      ...previous,
                      sessionName: event.target.value,
                    }))}
                    placeholder="telegram_translator"
                  />
                </label>
                <label>
                  <span>Phone number</span>
                  <input
                    type="text"
                    value={connectForm.phone}
                    onChange={(event) => setConnectForm((previous) => ({
                      ...previous,
                      phone: event.target.value,
                    }))}
                    placeholder="+254..."
                  />
                </label>
              </>
            ) : null}

            {authStep === 'code' ? (
              <label>
                <span>Verification code</span>
                <input
                  type="text"
                  value={authValue}
                  onChange={(event) => setAuthValue(event.target.value)}
                  placeholder="12345"
                />
              </label>
            ) : null}

            {authStep === 'password' ? (
              <label>
                <span>Two-factor password</span>
                <input
                  type="password"
                  value={authValue}
                  onChange={(event) => setAuthValue(event.target.value)}
                  placeholder="Telegram password"
                />
              </label>
            ) : null}

            <div className="connect-form__actions">
              <button type="submit" className="primary-button" disabled={isPending}>
                {authLabel}
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={handleDisconnect}
                disabled={!status?.connected}
              >
                Disconnect
              </button>
            </div>
          </form>

          <div className="settings-row">
            <label>
              <span>Target language</span>
              <select
                value={targetLanguage}
                onChange={(event) => void handleTargetLanguageChange(event.target.value)}
              >
                {LANGUAGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="status-copy">
            <strong>{status?.message || 'Idle'}</strong>
            {status?.last_error ? <span>{status.last_error}</span> : null}
          </div>
        </section>

        <section className="panel channels-card">
          <div className="panel__header">
            <div>
              <h2>Channels</h2>
              <p>{channels.length} available</p>
            </div>
            <button
              type="button"
              className="ghost-button"
              onClick={handleRefreshChannels}
              disabled={!status?.authorized || loadingChannels}
            >
              {loadingChannels ? 'Loading...' : 'Reload'}
            </button>
          </div>

          <label className="search-box">
            <span className="sr-only">Search channels</span>
            <input
              type="text"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search channels or previews"
            />
          </label>

          <div className="channels-list">
            {visibleChannels.length > 0 ? (
              visibleChannels.map((channel) => (
                <ChannelItem
                  key={channel.id}
                  channel={channel}
                  active={channel.id === selectedChannelId}
                  onSelect={(channelId) => void selectChannel(channelId, channels)}
                />
              ))
            ) : (
              <div className="empty-state">
                <h3>No channels yet</h3>
                <p>
                  Connect Telegram first, then pick a channel to translate.
                </p>
              </div>
            )}
          </div>
        </section>
      </aside>

      <main className="workspace">
        <header className="workspace-header panel">
          <div>
            <div className="workspace-header__eyebrow">
              {selectedChannel ? selectedChannel.kind : 'No channel selected'}
            </div>
            <h2>{selectedChannel?.title || 'Choose a Telegram channel'}</h2>
            <p>
              Scroll upward to load older messages. New translations appear live while the channel is open.
            </p>
          </div>

          <div className="workspace-header__actions">
            <button
              type="button"
              className="ghost-button"
              onClick={reloadCurrentChannel}
              disabled={!selectedChannelId || loadingMessages}
            >
              Reload feed
            </button>
            <div className="workspace-header__meta">
              <span>{messages.length} messages</span>
              <span>{pendingLiveCount > 0 ? `${pendingLiveCount} live` : 'Live'}</span>
            </div>
          </div>
        </header>

        <section className="feed-panel panel">
          <div className="feed-panel__topline">
            <span>{loadingMessages ? 'Loading messages...' : notice}</span>
            {loadingOlder ? <span>Fetching older messages...</span> : null}
          </div>

          <div
            ref={feedRef}
            className="feed"
            onScroll={handleScroll}
          >
            {messages.length > 0 ? (
              messages.map((message) => (
                <MessageCard key={message.id} message={message} />
              ))
            ) : (
              <div className="feed-empty">
                <h3>No translated messages yet</h3>
                <p>
                  Choose a channel to fetch the latest history and start translating.
                </p>
              </div>
            )}
          </div>

          {pendingLiveCount > 0 ? (
            <button type="button" className="jump-button" onClick={jumpToLatest}>
              Jump to latest
              <span>{pendingLiveCount}</span>
            </button>
          ) : null}
        </section>
      </main>
    </div>
  );
}

export default App;
