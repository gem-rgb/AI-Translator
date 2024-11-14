import {
  type ChangeEvent,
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
  ChatContextResponse,
  ConsensusTranslateResponse,
  LiveCaptionFrame,
  LiveEvent,
  MessageRecord,
  MetricsResponse,
  ProviderCatalogResponse,
  TelegramStatus,
  TranscriptionResult,
  TranslationResult,
} from './types';

const LANGUAGE_OPTIONS = [
  { value: 'sw', label: 'Kiswahili' },
  { value: 'mer', label: 'Kimeru (experimental)' },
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

const SOURCE_LANGUAGE_OPTIONS = [{ value: 'auto', label: 'Auto detect' }, ...LANGUAGE_OPTIONS];

const CHAT_MODE_OPTIONS = [
  { value: 'auto', label: 'Auto' },
  { value: 'manual', label: 'Manual' },
  { value: 'always', label: 'Always translate' },
];

const TRANSLATION_PROVIDER_OPTIONS = [
  { value: 'google', label: 'Google' },
  { value: 'mymemory', label: 'MyMemory' },
  { value: 'pons', label: 'PONS' },
  { value: 'linguee', label: 'Linguee' },
  { value: 'offline', label: 'Offline model' },
  { value: 'openai', label: 'OpenAI' },
  { value: 'deepl', label: 'DeepL' },
];

const TRANSLATION_STYLE_OPTIONS = [
  { value: 'neutral', label: 'Neutral' },
  { value: 'formal', label: 'Formal' },
  { value: 'casual', label: 'Casual' },
  { value: 'academic', label: 'Academic' },
  { value: 'conversational', label: 'Conversational' },
  { value: 'simplified', label: 'Simplified' },
  { value: 'technical', label: 'Technical' },
];

const TRANSLATION_DOMAIN_OPTIONS = [
  { value: 'general', label: 'General' },
  { value: 'business', label: 'Business' },
  { value: 'legal', label: 'Legal' },
  { value: 'medical', label: 'Medical' },
  { value: 'academic', label: 'Academic' },
];

const TRANSLATION_ROUTER_OPTIONS = [
  { value: 'smart', label: 'Smart' },
  { value: 'manual', label: 'Manual' },
];

const BILLING_PLAN_OPTIONS = [
  { value: 'starter', label: 'Starter', description: 'Solo workflows and internal demos.' },
  { value: 'pro', label: 'Pro', description: 'Production usage with quality routing.' },
  { value: 'team', label: 'Team', description: 'Shared access and expanded limits.' },
  { value: 'enterprise', label: 'Enterprise', description: 'Custom controls and high-volume use.' },
];

const BILLING_CYCLE_OPTIONS = [
  { value: 'monthly', label: 'Monthly' },
  { value: 'annual', label: 'Annual' },
];

const BILLING_CURRENCY_OPTIONS = [
  { value: 'USD', label: 'USD' },
  { value: 'EUR', label: 'EUR' },
  { value: 'KES', label: 'KES' },
  { value: 'GBP', label: 'GBP' },
];

const SPEECH_STT_OPTIONS = [
  { value: 'auto', label: 'Auto' },
  { value: 'whisper', label: 'Whisper' },
  { value: 'openai-whisper', label: 'OpenAI Whisper' },
  { value: 'vosk', label: 'Vosk' },
];

const SPEECH_TTS_OPTIONS = [
  { value: 'auto', label: 'Auto' },
  { value: 'coqui', label: 'Coqui' },
  { value: 'google', label: 'Google' },
];

interface TranslationSettingsState {
  provider: string;
  style: string;
  domain: string;
  router: string;
  multiProvider: boolean;
  qualityGate: boolean;
}

const DEFAULT_TRANSLATION_SETTINGS: TranslationSettingsState = {
  provider: 'google',
  style: 'neutral',
  domain: 'general',
  router: 'smart',
  multiProvider: false,
  qualityGate: false,
};

interface BillingSettingsState {
  plan: string;
  cycle: string;
  currency: string;
  ratePerMillionChars: string;
  characterQuota: string;
  apiKeyName: string;
  apiKey: string;
  rateLimitPerMinute: string;
  rateLimitPerDay: string;
}

const DEFAULT_BILLING_SETTINGS: BillingSettingsState = {
  plan: 'starter',
  cycle: 'monthly',
  currency: 'USD',
  ratePerMillionChars: '12',
  characterQuota: '1000000',
  apiKeyName: 'Primary API key',
  apiKey: '',
  rateLimitPerMinute: '120',
  rateLimitPerDay: '50000',
};

interface SpeechSettingsState {
  sttProvider: string;
  ttsProvider: string;
  whisperModel: string;
  openaiWhisperModel: string;
  coquiTtsModel: string;
  coquiTtsGpu: boolean;
  voskModelPath: string;
  autoVoiceReply: boolean;
}

const DEFAULT_SPEECH_SETTINGS: SpeechSettingsState = {
  sttProvider: 'whisper',
  ttsProvider: 'coqui',
  whisperModel: 'base',
  openaiWhisperModel: 'whisper-1',
  coquiTtsModel: 'tts_models/en/ljspeech/tacotron2-DDC',
  coquiTtsGpu: false,
  voskModelPath: '',
  autoVoiceReply: false,
};

interface VoiceLabState {
  fileName: string;
  file: File | null;
  transcript: string;
  translation: TranslationResult | null;
  transcription: TranscriptionResult | null;
  outputAudioUrl: string;
  autoSpeak: boolean;
  translate: boolean;
  targetLanguage: string;
  sourceLanguage: string;
  style: string;
  domain: string;
  translationProvider: string;
}

const DEFAULT_VOICE_LAB: VoiceLabState = {
  fileName: '',
  file: null,
  transcript: '',
  translation: null,
  transcription: null,
  outputAudioUrl: '',
  autoSpeak: false,
  translate: true,
  targetLanguage: 'en',
  sourceLanguage: 'auto',
  style: 'neutral',
  domain: 'general',
  translationProvider: 'google',
};

type LiveStudioKind = 'translation' | 'consensus' | 'caption';
type SocketStatus = 'closed' | 'connecting' | 'open' | 'error';

interface LiveTranslationEntry {
  id: string;
  kind: LiveStudioKind;
  input: string;
  output: string;
  provider: string;
  route: string;
  targetLanguage: string;
  status: 'pending' | 'done' | 'error';
  latencyMs?: number;
  error?: string;
  sourceLanguage?: string;
  confidence?: number;
  alternatives?: string[];
  dialect?: string;
  intentType?: string;
  emotion?: string;
  safety?: string;
}

interface DeveloperCatalogState {
  providers: string[];
  translation: Array<Record<string, unknown>>;
  speech: {
    stt: Array<Record<string, unknown>>;
    tts: Array<Record<string, unknown>>;
  };
  current: string;
}

const DEFAULT_DEVELOPER_CATALOG: DeveloperCatalogState = {
  providers: [],
  translation: [],
  speech: {
    stt: [],
    tts: [],
  },
  current: 'google',
};

type AuthStep = 'connect' | 'code' | 'password';

interface ConnectFormState {
  apiId: string;
  apiHash: string;
  sessionName: string;
  phone: string;
}

interface TranscriptFormState {
  title: string;
  transcript: string;
}

function toneForState(state: string) {
  if (state === 'ready') return 'good';
  if (state === 'error') return 'danger';
  if (
    state === 'awaiting_code' ||
    state === 'awaiting_password' ||
    state === 'awaiting_phone' ||
    state === 'awaiting_setup'
  ) {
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

function formatCompactNumber(value: number) {
  return new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(value);
}

function formatCurrency(value: number, currency: string) {
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${currency} ${value.toFixed(2)}`;
  }
}

function formatBytes(value: number) {
  if (!Number.isFinite(value) || value <= 0) {
    return '0 B';
  }

  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let size = value;
  let index = 0;

  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }

  return `${size.toFixed(size >= 10 || index === 0 ? 0 : 1)} ${units[index]}`;
}

function toNumber(value: unknown, fallback = 0) {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === 'string') {
    const parsed = Number.parseFloat(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }
  return fallback;
}

function generateBillingApiKey() {
  const uuid = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID().replace(/-/g, '')
    : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`;
  return `sk_${uuid}`;
}

function arrayBufferToBase64(buffer: ArrayBuffer) {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  const chunkSize = 0x8000;
  for (let index = 0; index < bytes.length; index += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunkSize));
  }
  return btoa(binary);
}

function safeObjectUrl(nextUrl: string, previousUrl: string) {
  if (previousUrl && previousUrl.startsWith('blob:')) {
    URL.revokeObjectURL(previousUrl);
  }
  return nextUrl;
}

function providerLabel(name: string | undefined, options: Array<{ value: string; label: string }>) {
  const match = options.find((option) => option.value === name);
  return match?.label ?? name ?? 'Unknown';
}

function liveStatusTone(status: 'closed' | 'connecting' | 'open' | 'error') {
  if (status === 'open') return 'good';
  if (status === 'connecting') return 'warn';
  if (status === 'error') return 'danger';
  return 'idle';
}

function messageBadge(message: MessageRecord) {
  const source = (message.source_lang || 'auto').toUpperCase();
  const target = (message.target_lang || 'EN').toUpperCase();
  return message.was_translated ? `${source} -> ${target}` : `${source} | original`;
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

function studioKindLabel(kind: LiveStudioKind) {
  if (kind === 'consensus') return 'Consensus';
  if (kind === 'caption') return 'Caption';
  return 'Translation';
}

function formatConfidenceLabel(value?: number) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '';
  }

  return `${Math.round(value * 100)}% confidence`;
}

function syncFormFromStatus(previous: ConnectFormState, status: TelegramStatus): ConnectFormState {
  return {
    apiId: status.api_id || previous.apiId,
    apiHash: status.api_hash || previous.apiHash,
    sessionName: status.session_name || previous.sessionName,
    phone: status.phone || previous.phone,
  };
}

function syncChatContextFromStatus(status: TelegramStatus, chatId: string): ChatContextResponse {
  const dominantLanguage = status.chat_dominant_language || 'auto';
  const translationMode = status.chat_translation_mode || 'auto';
  const lastDetectedLanguages = status.chat_last_detected_languages || [];

  return {
    chat_id: chatId,
    dominant_language: dominantLanguage,
    last_detected_languages: lastDetectedLanguages,
    translation_mode: translationMode,
    auto_translate: translationMode !== 'manual',
    language_counts: {},
    message_count: lastDetectedLanguages.length,
    updated_at: new Date().toISOString(),
  };
}

function applyChatContextToStatus(
  previous: TelegramStatus | null,
  context: ChatContextResponse,
): TelegramStatus | null {
  if (!previous) {
    return previous;
  }

  return {
    ...previous,
    chat_dominant_language: context.dominant_language,
    chat_translation_mode: context.translation_mode,
    chat_last_detected_languages: context.last_detected_languages,
  };
}

function syncTranslationSettingsFromStatus(
  previous: TranslationSettingsState,
  status: TelegramStatus,
): TranslationSettingsState {
  return {
    provider: status.translation_provider || previous.provider,
    style: status.translation_style || previous.style,
    domain: status.translation_domain || previous.domain,
    router: status.translation_router || previous.router,
    multiProvider:
      typeof status.translation_multi_provider === 'boolean'
        ? status.translation_multi_provider
        : previous.multiProvider,
    qualityGate:
      typeof status.translation_quality_gate === 'boolean'
        ? status.translation_quality_gate
        : previous.qualityGate,
  };
}

function syncBillingSettingsFromStatus(
  previous: BillingSettingsState,
  status: TelegramStatus,
): BillingSettingsState {
  return {
    plan: status.billing_plan || previous.plan,
    cycle: status.billing_cycle || previous.cycle,
    currency: status.billing_currency || previous.currency,
    ratePerMillionChars:
      typeof status.billing_rate_per_million_chars === 'number'
        ? String(status.billing_rate_per_million_chars)
        : previous.ratePerMillionChars,
    characterQuota:
      typeof status.billing_character_quota === 'number'
        ? String(status.billing_character_quota)
        : previous.characterQuota,
    apiKeyName: status.billing_api_key_name || previous.apiKeyName,
    apiKey: typeof status.billing_api_key === 'string' ? status.billing_api_key : previous.apiKey,
    rateLimitPerMinute:
      typeof status.rate_limit_per_minute === 'number'
        ? String(status.rate_limit_per_minute)
        : previous.rateLimitPerMinute,
    rateLimitPerDay:
      typeof status.rate_limit_per_day === 'number'
        ? String(status.rate_limit_per_day)
        : previous.rateLimitPerDay,
  };
}

function syncSpeechSettingsFromStatus(
  previous: SpeechSettingsState,
  status: TelegramStatus,
): SpeechSettingsState {
  return {
    sttProvider: status.speech_stt_provider || previous.sttProvider,
    ttsProvider: status.speech_tts_provider || previous.ttsProvider,
    whisperModel: status.whisper_model || previous.whisperModel,
    openaiWhisperModel: status.openai_whisper_model || previous.openaiWhisperModel,
    coquiTtsModel: status.coqui_tts_model || previous.coquiTtsModel,
    coquiTtsGpu:
      typeof status.coqui_tts_gpu === 'boolean' ? status.coqui_tts_gpu : previous.coquiTtsGpu,
    voskModelPath: status.vosk_model_path || previous.voskModelPath,
    autoVoiceReply:
      typeof status.telegram_auto_voice_reply === 'boolean'
        ? status.telegram_auto_voice_reply
        : previous.autoVoiceReply,
  };
}

function sourceKindLabel(kind: string | undefined) {
  if (kind === 'transcript') return 'Imported transcript';
  if (kind === 'channel') return 'Telegram channel';
  if (!kind) return 'Conversation source';
  return kind.replace(/_/g, ' ');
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

function SourceItem({
  source,
  active,
  onSelect,
}: {
  source: ChannelSummary;
  active: boolean;
  onSelect: (sourceId: string) => void;
}) {
  return (
    <button
      type="button"
      className={`channel-item ${active ? 'active' : ''}`}
      onClick={() => onSelect(source.id)}
    >
      <div className="channel-item__top">
        <span className="channel-item__title">{source.title}</span>
        <span className="channel-item__kind">{source.kind}</span>
      </div>
      <div className="channel-item__meta">
        {source.username ? `@${source.username}` : source.kind === 'transcript' ? 'Imported text source' : 'Private source'}
      </div>
      {source.last_message ? (
        <p className="channel-item__preview">{source.last_message}</p>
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
  const speaker = message.speaker?.trim() || '';
  const timestampLabel = message.timestamp_label?.trim() || '';
  const details = [speaker, timestampLabel].filter(Boolean).join(' | ');
  const isVoiceNote =
    message.content_kind === 'voice_note' ||
    message.media_kind === 'audio' ||
    Boolean(message.audio_filename);
  const voiceSummary = [
    message.audio_filename || '',
    message.transcription_provider ? `STT ${message.transcription_provider}` : '',
    message.transcription_model ? message.transcription_model : '',
    message.segments?.length ? `${message.segments.length} segments` : '',
  ].filter(Boolean);

  return (
    <article className="message-card">
      <div className="message-card__top">
        <span className="message-card__badge">{messageBadge(message)}</span>
        <span className="message-card__time">{formatTimestamp(message.date)}</span>
      </div>
      {details ? <div className="message-card__meta">{details}</div> : null}
      {isVoiceNote ? (
        <div className="message-card__voice">
          <span className="message-card__voice-tag">Voice note</span>
          <div className="message-card__voice-meta">
            {voiceSummary.map((item) => (
              <span key={item}>{item}</span>
            ))}
          </div>
        </div>
      ) : null}
      <div className="message-card__body">
        <p className="message-card__translated">{translated || original}</p>
        {isVoiceNote && message.transcribed_text ? (
          <div className="message-card__transcript">
            <span>Transcript</span>
            <p>{message.transcribed_text}</p>
          </div>
        ) : null}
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

function ConversationApp() {
  const [status, setStatus] = useState<TelegramStatus | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [sources, setSources] = useState<ChannelSummary[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState('');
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
  const [chatContext, setChatContext] = useState<ChatContextResponse | null>(null);
  const [translationSettings, setTranslationSettings] = useState<TranslationSettingsState>(
    DEFAULT_TRANSLATION_SETTINGS,
  );
  const [billingSettings, setBillingSettings] = useState<BillingSettingsState>(
    DEFAULT_BILLING_SETTINGS,
  );
  const [speechSettings, setSpeechSettings] = useState<SpeechSettingsState>(
    DEFAULT_SPEECH_SETTINGS,
  );
  const [voiceLab, setVoiceLab] = useState<VoiceLabState>(DEFAULT_VOICE_LAB);
  const [developerCatalog, setDeveloperCatalog] = useState<DeveloperCatalogState>(
    DEFAULT_DEVELOPER_CATALOG,
  );
  const [liveStudioInput, setLiveStudioInput] = useState('');
  const [liveStudioEntries, setLiveStudioEntries] = useState<LiveTranslationEntry[]>([]);
  const [liveStudioStatus, setLiveStudioStatus] = useState<SocketStatus>('closed');
  const [consensusInput, setConsensusInput] = useState('');
  const [consensusEntries, setConsensusEntries] = useState<LiveTranslationEntry[]>([]);
  const [captionInput, setCaptionInput] = useState('');
  const [captionAudioFile, setCaptionAudioFile] = useState<File | null>(null);
  const [captionEntries, setCaptionEntries] = useState<LiveTranslationEntry[]>([]);
  const [captionStatus, setCaptionStatus] = useState<SocketStatus>('closed');
  const [captionRecording, setCaptionRecording] = useState(false);
  const [search, setSearch] = useState('');
  const [notice, setNotice] = useState('Connecting to the local conversation bridge...');
  const [hasMore, setHasMore] = useState(false);
  const [loadingSources, setLoadingSources] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [importingTranscript, setImportingTranscript] = useState(false);
  const [pendingLiveCount, setPendingLiveCount] = useState(0);
  const [isPending, startTransition] = useTransition();
  const [transcriptForm, setTranscriptForm] = useState<TranscriptFormState>({
    title: 'Imported transcript',
    transcript: '',
  });
  const [transcriptFileName, setTranscriptFileName] = useState('');

  const deferredSearch = useDeferredValue(search);

  const feedRef = useRef<HTMLDivElement | null>(null);
  const liveSourceRef = useRef<EventSource | null>(null);
  const liveStudioSocketRef = useRef<WebSocket | null>(null);
  const captionSocketRef = useRef<WebSocket | null>(null);
  const captionRecorderRef = useRef<MediaRecorder | null>(null);
  const captionStreamRef = useRef<MediaStream | null>(null);
  const captionSessionIdRef = useRef('');
  const captionChunkIndexRef = useRef(0);
  const captionRecordingRef = useRef(false);
  const selectedSourceIdRef = useRef('');
  const oldestMessageIdRef = useRef<number | null>(null);
  const shouldStickToBottomRef = useRef(false);
  const prependStateRef = useRef<{ height: number; top: number } | null>(null);
  const isNearBottomRef = useRef(true);
  const voiceAudioUrlRef = useRef('');

  async function loadMetrics() {
    try {
      const snapshot = await api.metrics();
      setMetrics(snapshot);
    } catch {
      // Keep the dashboard usable even if metrics are temporarily unavailable.
    }
  }

  function applyChatContextResponse(response: ChatContextResponse) {
    setChatContext(response);
    setStatus((previous) => applyChatContextToStatus(previous, response));
  }

  async function refreshChatContext(chatId: string, fallbackStatus?: TelegramStatus | null) {
    if (!chatId) {
      setChatContext(null);
      return null;
    }

    try {
      const response = await api.chatContext(chatId);
      applyChatContextResponse(response);
      return response;
    } catch {
      const fallback = fallbackStatus ?? status;
      if (fallback) {
        const derived = syncChatContextFromStatus(fallback, chatId);
        applyChatContextResponse(derived);
        return derived;
      }
      setChatContext(null);
      return null;
    }
  }

  useEffect(() => {
    selectedSourceIdRef.current = selectedSourceId;
  }, [selectedSourceId]);

  useEffect(() => {
    if (!status) return;
    setTranslationSettings((previous) => syncTranslationSettingsFromStatus(previous, status));
    setBillingSettings((previous) => syncBillingSettingsFromStatus(previous, status));
    setSpeechSettings((previous) => syncSpeechSettingsFromStatus(previous, status));
    setVoiceLab((previous) => ({
      ...previous,
      targetLanguage: status.target_language || previous.targetLanguage,
    }));
  }, [status]);

  useEffect(() => {
    let mounted = true;

    async function loadProviderCatalog() {
      try {
        const response = await api.providers();
        if (!mounted) return;
        setDeveloperCatalog(response);
      } catch {
        if (!mounted) return;
      }
    }

    void loadProviderCatalog();
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    let mounted = true;

    async function refreshMetrics() {
      try {
        const snapshot = await api.metrics();
        if (!mounted) return;
        setMetrics(snapshot);
      } catch {
        if (!mounted) return;
      }
    }

    void refreshMetrics();
    const interval = window.setInterval(() => {
      void refreshMetrics();
    }, 30000);

    return () => {
      mounted = false;
      window.clearInterval(interval);
    };
  }, []);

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

        if (current.channels_count > 0 || current.selected_source_id || current.authorized) {
          await loadSources(current.selected_source_id || current.selected_channel_id || '');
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
  }, [messages, selectedSourceId]);

  async function loadSources(preferredSourceId = '') {
    setLoadingSources(true);
    try {
      const response = await api.sources();
      startTransition(() => {
        setSources(response.channels);
      });
      setStatus(response.status);
      setTargetLanguage(response.status.target_language || 'en');
      setConnectForm((previous) => syncFormFromStatus(previous, response.status));
      setAuthStep(
        response.status.state === 'awaiting_code'
          ? 'code'
          : response.status.state === 'awaiting_password'
            ? 'password'
            : 'connect',
      );

      const nextSource =
        preferredSourceId ||
        response.status.selected_source_id ||
        response.status.selected_channel_id ||
        response.channels[0]?.id ||
        '';

      if (nextSource) {
        await selectSource(nextSource, response.channels);
      } else {
        closeLiveStream();
        setSelectedSourceId('');
        setChatContext(null);
        setMessages([]);
        setHasMore(false);
        oldestMessageIdRef.current = null;
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
    } finally {
      setLoadingSources(false);
    }
  }

  function closeLiveStream() {
    if (liveSourceRef.current) {
      liveSourceRef.current.close();
      liveSourceRef.current = null;
    }
  }

  function openLiveStream(sourceId: string) {
    closeLiveStream();

    const source = new EventSource(api.liveUrl(sourceId));
    liveSourceRef.current = source;

    const handlePayload = (event: MessageEvent<string>) => {
      try {
        const payload = JSON.parse(event.data) as LiveEvent;
        if (payload.message.channel_id !== selectedSourceIdRef.current) {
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
    source.addEventListener('voice_note', handlePayload as EventListener);

    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        setNotice('Live stream closed. Reconnecting if needed.');
      }
    };
  }

  async function selectSource(sourceId: string, snapshotSources?: ChannelSummary[]) {
    if (!sourceId) return;

    setSelectedSourceId(sourceId);
    selectedSourceIdRef.current = sourceId;
    setPendingLiveCount(0);
    shouldStickToBottomRef.current = false;
    closeLiveStream();

    setLoadingMessages(true);
    setNotice('Loading source history...');

    try {
      const response = await api.selectChannel(sourceId);
      setStatus(response.status);
      setConnectForm((previous) => syncFormFromStatus(previous, response.status));
      setTargetLanguage(response.status.target_language || 'en');

      const currentSources = snapshotSources ?? sources;
      const selectedMeta =
        currentSources.find((item) => item.id === response.channel.id) ?? response.channel;

      await refreshChatContext(selectedMeta.id, response.status);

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
      setSelectedSourceId(selectedMeta.id);
      selectedSourceIdRef.current = selectedMeta.id;
      setNotice(`Viewing ${selectedMeta.title}`);
      shouldStickToBottomRef.current = true;
      openLiveStream(selectedMeta.id);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    } finally {
      setLoadingMessages(false);
    }
  }

  async function reloadCurrentSource() {
    if (!selectedSourceIdRef.current) return;
    await selectSource(selectedSourceIdRef.current);
  }

  async function loadOlderMessages() {
    if (loadingOlder || !hasMore || oldestMessageIdRef.current == null || !selectedSourceIdRef.current) {
      return;
    }

    setLoadingOlder(true);
    prependStateRef.current = {
      height: feedRef.current?.scrollHeight ?? 0,
      top: feedRef.current?.scrollTop ?? 0,
    };

    try {
      const response = await api.messages(
        selectedSourceIdRef.current,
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
          await loadSources(response.selected_source_id || response.selected_channel_id || '');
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
          await loadSources(response.selected_source_id || response.selected_channel_id || '');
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
          await loadSources(response.selected_source_id || response.selected_channel_id || '');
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
      setPendingLiveCount(0);
      setAuthStep('connect');
      setAuthValue('');
      closeLiveStream();
      setChatContext(null);

      if (response.channels_count > 0 || response.selected_source_id) {
        await loadSources(response.selected_source_id || response.selected_channel_id || '');
        return;
      }

      setSources([]);
      setSelectedSourceId('');
      setMessages([]);
      setHasMore(false);
      oldestMessageIdRef.current = null;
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
              ...response,
            }
          : previous
      ));
      setNotice(`Translation language set to ${nextLanguage}.`);

      if (selectedSourceIdRef.current) {
        await reloadCurrentSource();
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleChatModeChange(nextMode: string) {
    const chatId = selectedSourceIdRef.current;
    if (!chatId) return;

    setChatContext((previous) =>
      previous
        ? {
            ...previous,
            translation_mode: nextMode,
            auto_translate: nextMode !== 'manual',
          }
        : previous,
    );

    try {
      const response = await api.chatMode(chatId, nextMode);
      applyChatContextResponse(response);
      setNotice(`Conversation mode set to ${providerLabel(nextMode, CHAT_MODE_OPTIONS)}.`);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleChatLanguageChange(nextLanguage: string) {
    const chatId = selectedSourceIdRef.current;
    if (!chatId) return;

    setChatContext((previous) =>
      previous
        ? {
            ...previous,
            dominant_language: nextLanguage,
          }
        : previous,
    );

    try {
      const response = await api.chatLanguage(chatId, nextLanguage);
      applyChatContextResponse(response);
      setNotice(`Conversation language set to ${providerLabel(nextLanguage, LANGUAGE_OPTIONS)}.`);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleTranslationSettingsChange(
    nextSettings: Partial<TranslationSettingsState>,
  ) {
    const updated = {
      ...translationSettings,
      ...nextSettings,
    };

    try {
      const response = await api.settings({
        translation_provider: updated.provider,
        translation_style: updated.style,
        translation_domain: updated.domain,
        translation_router: updated.router,
        translation_multi_provider: updated.multiProvider,
        translation_quality_gate: updated.qualityGate,
      });

      setTranslationSettings(updated);
      setStatus((previous) => (
        previous
          ? {
              ...previous,
              ...response,
            }
          : previous
      ));
      setNotice('Translation settings updated.');

      if (selectedSourceIdRef.current) {
        await reloadCurrentSource();
      }
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  function handleBillingFieldChange(
    field: keyof BillingSettingsState,
    value: string,
  ) {
    setBillingSettings((previous) => ({
      ...previous,
      [field]: value,
    }));
  }

  async function persistBillingSettings(nextSettings: BillingSettingsState) {
    const response = await api.settings({
      billing_plan: nextSettings.plan,
      billing_cycle: nextSettings.cycle,
      billing_currency: nextSettings.currency,
      billing_rate_per_million_chars: toNumber(nextSettings.ratePerMillionChars, 12),
      billing_character_quota: Math.max(0, Math.round(toNumber(nextSettings.characterQuota, 0))),
      billing_api_key_name: nextSettings.apiKeyName,
      billing_api_key: nextSettings.apiKey,
      rate_limit_per_minute: Math.max(0, Math.round(toNumber(nextSettings.rateLimitPerMinute, 0))),
      rate_limit_per_day: Math.max(0, Math.round(toNumber(nextSettings.rateLimitPerDay, 0))),
    });

    setBillingSettings(nextSettings);
    setStatus((previous) => (
      previous
        ? {
            ...previous,
            ...response,
          }
        : previous
    ));
    setNotice('Billing settings updated.');
    await loadMetrics();
  }

  async function handleBillingSettingsSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await persistBillingSettings(billingSettings);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleGenerateBillingApiKey() {
    const nextSettings = {
      ...billingSettings,
      apiKey: generateBillingApiKey(),
    };

    try {
      await persistBillingSettings(nextSettings);
      setNotice('Generated a new local API key.');
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  function handleSpeechFieldChange(field: keyof SpeechSettingsState, value: string | boolean) {
    setSpeechSettings((previous) => ({
      ...previous,
      [field]: value,
    }));
  }

  async function handleSpeechSettingsSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    try {
      const response = await api.settings({
        speech_stt_provider: speechSettings.sttProvider,
        speech_tts_provider: speechSettings.ttsProvider,
        whisper_model: speechSettings.whisperModel,
        openai_whisper_model: speechSettings.openaiWhisperModel,
        coqui_tts_model: speechSettings.coquiTtsModel,
        coqui_tts_gpu: speechSettings.coquiTtsGpu,
        vosk_model_path: speechSettings.voskModelPath,
        telegram_auto_voice_reply: speechSettings.autoVoiceReply,
      });

      setStatus((previous) => (
        previous
          ? {
              ...previous,
              ...response,
            }
          : previous
      ));
      setNotice('Voice settings updated.');
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  function handleVoiceFieldChange(field: keyof VoiceLabState, value: string | boolean | File | null) {
    setVoiceLab((previous) => ({
      ...previous,
      [field]: value,
    }));
  }

  async function handleVoiceFileChange(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0] || null;
    if (!file) {
      return;
    }

    handleVoiceFieldChange('file', file);
    handleVoiceFieldChange('fileName', file.name);
    handleVoiceFieldChange('transcript', '');
    handleVoiceFieldChange('translation', null);
    handleVoiceFieldChange('transcription', null);

    if (voiceLab.outputAudioUrl) {
      URL.revokeObjectURL(voiceLab.outputAudioUrl);
      handleVoiceFieldChange('outputAudioUrl', '');
    }

    setNotice(`Loaded ${file.name}. Click transcribe to convert the audio note.`);
    input.value = '';
  }

  async function synthesizeVoiceOutput(text: string, providerOverride?: string) {
    const output = text.trim();
    if (!output) {
      return;
    }

    const blob = await api.speak({
      text: output,
      target_lang: voiceLab.targetLanguage || targetLanguage,
      provider: providerOverride || speechSettings.ttsProvider,
      style: voiceLab.style,
      domain: voiceLab.domain,
    });
    const nextUrl = URL.createObjectURL(blob);
    setVoiceLab((previous) => {
      if (previous.outputAudioUrl) {
        URL.revokeObjectURL(previous.outputAudioUrl);
      }
      return {
        ...previous,
        outputAudioUrl: nextUrl,
      };
    });
  }

  async function handleVoiceTranscribe(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();

    const file = voiceLab.file;
    if (!file) {
      setNotice('Choose a Telegram voice note or audio file first.');
      return;
    }

    try {
      const audioBase64 = arrayBufferToBase64(await file.arrayBuffer());
      const response = await api.transcribe({
        audio_base64: audioBase64,
        filename: file.name,
        provider: speechSettings.sttProvider,
        language: voiceLab.sourceLanguage === 'auto' ? undefined : voiceLab.sourceLanguage,
        translate: voiceLab.translate,
        target_lang: voiceLab.targetLanguage,
        style: voiceLab.style,
        domain: voiceLab.domain,
        conversation_id: selectedSourceIdRef.current || status?.selected_source_id || undefined,
        translation_provider: voiceLab.translationProvider,
      });

      setVoiceLab((previous) => {
        if (previous.outputAudioUrl) {
          URL.revokeObjectURL(previous.outputAudioUrl);
        }
        return {
          ...previous,
          transcript: response.transcript || response.text || '',
          transcription: response,
          translation: response.translation || null,
        };
      });

      const speakTarget = response.translation?.translated || response.transcript || response.text;
      if (voiceLab.autoSpeak && speakTarget) {
        await synthesizeVoiceOutput(speakTarget, speechSettings.ttsProvider);
      }

      setNotice(`Transcribed ${file.name} with ${response.provider}.`);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleVoiceSpeak(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const text = (voiceLab.translation?.translated || voiceLab.transcript || '').trim();
    if (!text) {
      setNotice('Add text or transcribe audio before generating speech.');
      return;
    }

    try {
      await synthesizeVoiceOutput(text);
      setNotice('Generated voice output.');
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  function resetVoiceLab() {
    setVoiceLab((previous) => {
      if (previous.outputAudioUrl) {
        URL.revokeObjectURL(previous.outputAudioUrl);
      }

      return {
        ...DEFAULT_VOICE_LAB,
        targetLanguage: targetLanguage || previous.targetLanguage,
        sourceLanguage: 'auto',
        style: translationSettings.style,
        domain: translationSettings.domain,
        translationProvider: translationSettings.provider,
      };
    });
  }

  function ensureLiveStudioSocket() {
    const current = liveStudioSocketRef.current;
    if (current && (current.readyState === WebSocket.OPEN || current.readyState === WebSocket.CONNECTING)) {
      return current;
    }

    const socket = new WebSocket(api.liveTranslateUrl());
    liveStudioSocketRef.current = socket;
    setLiveStudioStatus('connecting');

    socket.onopen = () => {
      setLiveStudioStatus('open');
    };

    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data as string) as {
          type?: string;
          id?: string;
          result?: TranslationResult;
          detail?: string;
        };

        if (payload.type === 'error') {
          const detail = payload.detail || 'Live translation failed.';
          setLiveStudioEntries((previous) =>
            previous.map((entry) =>
              entry.id === String(payload.id || '')
                ? { ...entry, status: 'error', error: detail }
                : entry,
            ),
          );
          return;
        }

        if (payload.type === 'translation' && payload.result) {
          const result = payload.result;
          const intent =
            result.intent && typeof result.intent === 'object'
              ? (result.intent as Record<string, unknown>)
              : null;
          const culturalFilter =
            result.cultural_filter && typeof result.cultural_filter === 'object'
              ? (result.cultural_filter as Record<string, unknown>)
              : null;
          setLiveStudioEntries((previous) =>
            previous.map((entry) =>
              entry.id === String(payload.id || '')
                ? {
                    ...entry,
                    output: result.translated || result.original || entry.output,
                    provider: result.provider || entry.provider,
                    route: result.route || entry.route,
                    targetLanguage: result.target_lang || entry.targetLanguage,
                    sourceLanguage: result.source_lang || entry.sourceLanguage,
                    latencyMs: result.latency_ms,
                    confidence: typeof result.confidence === 'number' ? result.confidence : entry.confidence,
                    dialect: typeof result.dialect === 'string' ? result.dialect : entry.dialect,
                    intentType: typeof intent?.type === 'string' ? intent.type : entry.intentType,
                    emotion: typeof intent?.emotion === 'string' ? intent.emotion : entry.emotion,
                    safety:
                      typeof culturalFilter?.reason === 'string'
                        ? culturalFilter.reason
                        : typeof culturalFilter?.safe === 'boolean'
                          ? culturalFilter.safe
                            ? 'Safe'
                            : 'Flagged'
                          : entry.safety,
                    status: 'done',
                  }
                : entry,
            ),
          );
        }
      } catch (error) {
        setLiveStudioStatus('error');
        setNotice(makeErrorMessage(error));
      }
    };

    socket.onerror = () => {
      setLiveStudioStatus('error');
    };

    socket.onclose = () => {
      setLiveStudioStatus('closed');
      if (liveStudioSocketRef.current === socket) {
        liveStudioSocketRef.current = null;
      }
    };

    return socket;
  }

  function ensureCaptionSocket() {
    const current = captionSocketRef.current;
    if (current && (current.readyState === WebSocket.OPEN || current.readyState === WebSocket.CONNECTING)) {
      return current;
    }

    const socket = new WebSocket(api.liveCaptionsUrl());
    captionSocketRef.current = socket;
    setCaptionStatus('connecting');

    socket.onopen = () => {
      setCaptionStatus('open');
    };

    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data as string) as {
          type?: string;
          id?: string;
          result?: LiveCaptionFrame;
          detail?: string;
        };

        if (payload.type === 'error') {
          const detail = payload.detail || 'Live captions failed.';
          setCaptionEntries((previous) =>
            previous.map((entry) =>
              entry.id === String(payload.id || '')
                ? { ...entry, status: 'error', error: detail }
                : entry,
            ),
          );
          return;
        }

        if (payload.type === 'caption' && payload.result) {
          const result = payload.result;
          const translation =
            result.translation && typeof result.translation === 'object'
              ? (result.translation as Record<string, unknown>)
              : null;
          const transcription =
            result.transcription && typeof result.transcription === 'object'
              ? (result.transcription as Record<string, unknown>)
              : null;
          const intent =
            result.intent && typeof result.intent === 'object'
              ? (result.intent as Record<string, unknown>)
              : null;
          const safety =
            result.safety && typeof result.safety === 'object'
              ? (result.safety as Record<string, unknown>)
              : null;
          const translatedText =
            (typeof translation?.translated === 'string' && translation.translated) ||
            (typeof translation?.translation === 'string' && translation.translation) ||
            result.transcript;
          const provider = typeof translation?.provider === 'string' ? translation.provider : 'caption';
          const sourceLanguage =
            (typeof translation?.source_lang === 'string' && translation.source_lang) ||
            (typeof transcription?.language === 'string' && transcription.language) ||
            'auto';
          const targetLanguageValue =
            typeof translation?.target_lang === 'string' ? translation.target_lang : targetLanguage;
          const confidence =
            typeof translation?.confidence === 'number' ? translation.confidence : undefined;
          const alternatives = Array.isArray(translation?.alternatives)
            ? translation.alternatives.filter((item): item is string => typeof item === 'string')
            : [];
          const safetyLabel =
            typeof safety?.reason === 'string'
              ? safety.reason
              : typeof safety?.safe === 'boolean'
                ? safety.safe
                  ? 'Safe'
                  : 'Flagged'
                : undefined;

          setCaptionEntries((previous) =>
            previous.map((entry) =>
              entry.id === String(payload.id || '')
                ? {
                    ...entry,
                    output: translatedText,
                    provider,
                    route: typeof translation?.route === 'string' ? translation.route : entry.route,
                    targetLanguage: targetLanguageValue,
                    sourceLanguage,
                    confidence,
                    alternatives,
                    dialect: typeof result.dialect === 'string' ? result.dialect : entry.dialect,
                    intentType: typeof intent?.type === 'string' ? intent.type : entry.intentType,
                    emotion: typeof intent?.emotion === 'string' ? intent.emotion : entry.emotion,
                    safety: safetyLabel,
                    latencyMs:
                      typeof translation?.latency_ms === 'number'
                        ? translation.latency_ms
                        : entry.latencyMs,
                    status: 'done',
                  }
                : entry,
            ),
          );
        }
      } catch (error) {
        setCaptionStatus('error');
        setNotice(makeErrorMessage(error));
      }
    };

    socket.onerror = () => {
      setCaptionStatus('error');
    };

    socket.onclose = () => {
      setCaptionStatus('closed');
      if (captionSocketRef.current === socket) {
        captionSocketRef.current = null;
      }
      if (captionRecorderRef.current || captionStreamRef.current) {
        cleanupCaptionMicCapture();
        setCaptionRecording(false);
      }
    };

    return socket;
  }

  function getCaptionMicMimeType() {
    if (typeof MediaRecorder === 'undefined') {
      return '';
    }

    const candidates = [
      'audio/webm;codecs=opus',
      'audio/webm',
      'audio/ogg;codecs=opus',
      'audio/mp4',
    ];

    return candidates.find((candidate) => MediaRecorder.isTypeSupported(candidate)) || '';
  }

  function getCaptionMicExtension(mimeType: string) {
    if (mimeType.includes('ogg')) return 'ogg';
    if (mimeType.includes('mp4')) return 'm4a';
    return 'webm';
  }

  function cleanupCaptionMicCapture() {
    const recorder = captionRecorderRef.current;
    const stream = captionStreamRef.current;

    captionRecorderRef.current = null;
    captionStreamRef.current = null;
    captionSessionIdRef.current = '';
    captionChunkIndexRef.current = 0;
    captionRecordingRef.current = false;

    if (recorder && recorder.state !== 'inactive') {
      try {
        recorder.stop();
      } catch {
        // Ignore stop errors during cleanup.
      }
    }

    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
  }

  function waitForCaptionSocketOpen(socket: WebSocket, timeoutMs = 5000) {
    if (socket.readyState === WebSocket.OPEN) {
      return Promise.resolve(socket);
    }

    if (socket.readyState === WebSocket.CLOSED || socket.readyState === WebSocket.CLOSING) {
      return Promise.reject(new Error('Caption socket is not available.'));
    }

    return new Promise<WebSocket>((resolve, reject) => {
      const timer = window.setTimeout(() => {
        cleanup();
        reject(new Error('Caption socket timed out while connecting.'));
      }, timeoutMs);

      const cleanup = () => {
        window.clearTimeout(timer);
        socket.removeEventListener('open', handleOpen);
        socket.removeEventListener('error', handleError);
        socket.removeEventListener('close', handleClose);
      };

      const handleOpen = () => {
        cleanup();
        resolve(socket);
      };

      const handleError = () => {
        cleanup();
        reject(new Error('Caption socket failed to open.'));
      };

      const handleClose = () => {
        cleanup();
        reject(new Error('Caption socket closed before it opened.'));
      };

      socket.addEventListener('open', handleOpen, { once: true });
      socket.addEventListener('error', handleError, { once: true });
      socket.addEventListener('close', handleClose, { once: true });
    });
  }

  async function sendCaptionAudioChunk(
    blob: Blob,
    sessionId: string,
    chunkIndex: number,
    provider: string,
    filenameBase: string,
  ) {
    const socket = captionSocketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      return;
    }

    const bytes = await blob.arrayBuffer();
    socket.send(
      JSON.stringify({
        id: sessionId,
        audio_base64: arrayBufferToBase64(bytes),
        filename: `${filenameBase}-${sessionId}-${chunkIndex}.${getCaptionMicExtension(blob.type || getCaptionMicMimeType())}`,
        provider,
        source_lang: 'auto',
        user_lang: targetLanguage,
        target_lang: targetLanguage,
        chat_id: selectedSourceIdRef.current || undefined,
        style: translationSettings.style,
        domain: translationSettings.domain,
        translation_mode: chatContext?.translation_mode || status?.chat_translation_mode || 'auto',
        metadata: {
          source: 'caption_microphone',
          chat_id: selectedSourceIdRef.current || undefined,
          stream_kind: 'microphone',
          chunk_index: chunkIndex,
          mime_type: blob.type || getCaptionMicMimeType() || 'audio/webm',
        },
      }),
    );
  }

  async function startCaptionMicCapture() {
    if (captionRecordingRef.current) {
      setNotice('Microphone capture is already running.');
      return;
    }

    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === 'undefined'
    ) {
      setNotice('This browser does not support live microphone capture.');
      return;
    }

    const socket = ensureCaptionSocket();
    try {
      await waitForCaptionSocketOpen(socket);
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const sessionId = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      const mimeType = getCaptionMicMimeType();
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);

      cleanupCaptionMicCapture();

      captionStreamRef.current = stream;
      captionRecorderRef.current = recorder;
      captionSessionIdRef.current = sessionId;
      captionChunkIndexRef.current = 0;
      captionRecordingRef.current = true;
      setCaptionRecording(true);
      setCaptionAudioFile(null);
      setCaptionInput('');

      setCaptionEntries((previous) => [
        {
          id: sessionId,
          kind: 'caption',
          input: 'Microphone live capture',
          output: 'Listening for speech...',
          provider: speechSettings.sttProvider || 'speech',
          route: 'microphone',
          targetLanguage,
          status: 'pending',
        },
        ...previous,
      ].slice(0, 20));

      recorder.ondataavailable = (event: BlobEvent) => {
        if (
          !captionRecordingRef.current ||
          captionRecorderRef.current !== recorder ||
          captionSessionIdRef.current !== sessionId ||
          !event.data ||
          event.data.size === 0
        ) {
          return;
        }

        const nextChunkIndex = captionChunkIndexRef.current + 1;
        captionChunkIndexRef.current = nextChunkIndex;
        void sendCaptionAudioChunk(
          event.data,
          captionSessionIdRef.current || sessionId,
          nextChunkIndex,
          speechSettings.sttProvider,
          'caption-mic',
        ).catch((error) => {
          setNotice(makeErrorMessage(error));
          cleanupCaptionMicCapture();
          setCaptionRecording(false);
        });
      };

      recorder.onerror = () => {
        if (captionRecorderRef.current !== recorder || captionSessionIdRef.current !== sessionId) {
          return;
        }
        setNotice('Microphone recording failed.');
        cleanupCaptionMicCapture();
        setCaptionRecording(false);
      };

      recorder.onstop = () => {
        if (captionRecorderRef.current !== recorder && captionSessionIdRef.current !== sessionId) {
          return;
        }
        captionRecordingRef.current = false;
        if (captionRecorderRef.current === recorder) {
          captionRecorderRef.current = null;
        }
        if (captionStreamRef.current === stream) {
          captionStreamRef.current.getTracks().forEach((track) => track.stop());
          captionStreamRef.current = null;
        }
        if (captionSessionIdRef.current === sessionId) {
          captionSessionIdRef.current = '';
          captionChunkIndexRef.current = 0;
          setCaptionRecording(false);
        }
      };

      recorder.start(900);
      setNotice('Microphone caption stream started.');
    } catch (error) {
      cleanupCaptionMicCapture();
      setCaptionRecording(false);
      setNotice(makeErrorMessage(error));
    }
  }

  function stopCaptionMicCapture() {
    if (!captionRecordingRef.current && !captionRecorderRef.current && !captionStreamRef.current) {
      return;
    }

    cleanupCaptionMicCapture();
    setCaptionRecording(false);
    setNotice('Microphone caption stream stopped.');
  }

  useEffect(() => {
    const socket = ensureLiveStudioSocket();
    return () => {
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close();
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const socket = ensureCaptionSocket();
    return () => {
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close();
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    return () => {
      if (voiceLab.outputAudioUrl) {
        URL.revokeObjectURL(voiceLab.outputAudioUrl);
      }
    };
  }, [voiceLab.outputAudioUrl]);

  useEffect(() => {
    return () => {
      cleanupCaptionMicCapture();
    };
  }, []);

  async function handleLiveStudioSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = liveStudioInput.trim();
    if (!text) {
      setNotice('Type a sentence to send through the live translation stream.');
      return;
    }

    const socket = ensureLiveStudioSocket();
    if (socket.readyState !== WebSocket.OPEN) {
      setNotice('Live translation is still connecting. Try again in a moment.');
      return;
    }

    const id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;

    setLiveStudioEntries((previous) => [
      {
        id,
        kind: 'translation',
        input: text,
        output: '',
        provider: 'pending',
        route: '',
        targetLanguage: targetLanguage,
        status: 'pending',
      },
      ...previous,
    ].slice(0, 20));

    socket.send(
      JSON.stringify({
        id,
        text,
        chat_id: selectedSourceIdRef.current || undefined,
        direction: 'outgoing',
        user_lang: targetLanguage,
        target_lang: targetLanguage,
        source_lang: 'auto',
        style: translationSettings.style,
        domain: translationSettings.domain,
        provider: translationSettings.provider,
        realtime: true,
        use_memory: true,
        quality_gate: translationSettings.qualityGate,
      }),
    );
    setLiveStudioInput('');
  }

  async function handleConsensusSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = consensusInput.trim();
    if (!text) {
      setNotice('Type a sentence to compare providers.');
      return;
    }

    const id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;

    setConsensusEntries((previous) => [
      {
        id,
        kind: 'consensus',
        input: text,
        output: '',
        provider: 'pending',
        route: 'consensus',
        targetLanguage,
        status: 'pending',
      },
      ...previous,
    ].slice(0, 20));

    try {
      const response: ConsensusTranslateResponse = await api.translateConsensus({
        text,
        chat_id: selectedSourceIdRef.current || undefined,
        user_lang: targetLanguage,
        source_lang: 'auto',
        target_lang: targetLanguage,
        provider: translationSettings.provider,
        style: translationSettings.style,
        domain: translationSettings.domain,
        preferred_providers: translationSettings.multiProvider
          ? [translationSettings.provider, 'google', 'mymemory', 'openai']
          : [translationSettings.provider],
        offline: translationSettings.provider === 'offline',
        use_memory: true,
        quality_gate: translationSettings.qualityGate,
        metadata: {
          source: 'consensus_panel',
          chat_id: selectedSourceIdRef.current || undefined,
        },
      });

      const intent = response.intent && typeof response.intent === 'object'
        ? (response.intent as Record<string, unknown>)
        : null;
      const safety = response.safety && typeof response.safety === 'object'
        ? (response.safety as Record<string, unknown>)
        : null;

      setConsensusEntries((previous) =>
        previous.map((entry) =>
          entry.id === id
            ? {
                ...entry,
                output: response.translated || response.translation || entry.output,
                provider: response.provider || entry.provider,
                route: response.provider === 'memory' ? 'translation_memory' : 'consensus',
                targetLanguage: response.target_lang || entry.targetLanguage,
                sourceLanguage: response.source_lang || entry.sourceLanguage,
                confidence: response.confidence,
                alternatives: response.alternatives || [],
                dialect: response.dialect || entry.dialect,
                intentType: typeof intent?.type === 'string' ? intent.type : entry.intentType,
                emotion: typeof intent?.emotion === 'string' ? intent.emotion : entry.emotion,
                safety:
                  typeof safety?.reason === 'string'
                    ? safety.reason
                    : typeof safety?.safe === 'boolean'
                      ? safety.safe
                        ? 'Safe'
                        : 'Flagged'
                      : entry.safety,
                status: 'done',
              }
            : entry,
        ),
      );
      setConsensusInput('');
      setNotice('Consensus translation complete.');
    } catch (error) {
      setConsensusEntries((previous) =>
        previous.map((entry) =>
          entry.id === id
            ? { ...entry, status: 'error', error: makeErrorMessage(error) }
            : entry,
        ),
      );
      setNotice(makeErrorMessage(error));
    }
  }

  function handleCaptionAudioFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0] || null;
    setCaptionAudioFile(file);
    if (file) {
      setNotice(`Loaded ${file.name} for caption streaming.`);
    }
    event.currentTarget.value = '';
  }

  async function handleCaptionSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = captionInput.trim();
    if (!text && !captionAudioFile) {
      setNotice('Type a caption or attach audio before streaming subtitles.');
      return;
    }

    const socket = ensureCaptionSocket();
    if (socket.readyState !== WebSocket.OPEN) {
      setNotice('Caption stream is still connecting. Try again in a moment.');
      return;
    }

    const id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;

    setCaptionEntries((previous) => [
      {
        id,
        kind: 'caption',
        input: captionAudioFile ? `Audio: ${captionAudioFile.name}` : text,
        output: '',
        provider: 'pending',
        route: 'captions',
        targetLanguage,
        status: 'pending',
      },
      ...previous,
    ].slice(0, 20));

    if (captionAudioFile) {
      const bytes = await captionAudioFile.arrayBuffer();
      socket.send(
        JSON.stringify({
          id,
          audio_base64: arrayBufferToBase64(bytes),
          filename: captionAudioFile.name,
          provider: speechSettings.sttProvider,
          source_lang: 'auto',
          user_lang: targetLanguage,
          target_lang: targetLanguage,
          chat_id: selectedSourceIdRef.current || undefined,
          style: translationSettings.style,
          domain: translationSettings.domain,
          translation_mode: chatContext?.translation_mode || status?.chat_translation_mode || 'auto',
          metadata: {
            source: 'caption_panel',
            chat_id: selectedSourceIdRef.current || undefined,
          },
        }),
      );
    } else {
      socket.send(
        JSON.stringify({
          id,
          text,
          provider: translationSettings.provider,
          source_lang: 'auto',
          user_lang: targetLanguage,
          target_lang: targetLanguage,
          chat_id: selectedSourceIdRef.current || undefined,
          style: translationSettings.style,
          domain: translationSettings.domain,
          translation_mode: chatContext?.translation_mode || status?.chat_translation_mode || 'auto',
          metadata: {
            source: 'caption_panel',
            chat_id: selectedSourceIdRef.current || undefined,
          },
        }),
      );
    }

    setCaptionInput('');
    setCaptionAudioFile(null);
    setNotice('Caption stream sent.');
  }

  async function handleDeveloperRefresh() {
    try {
      const response = await api.providers();
      setDeveloperCatalog(response);
      await loadMetrics();
      setNotice('Provider catalog refreshed.');
    } catch (error) {
      setNotice(makeErrorMessage(error));
    }
  }

  async function handleRefreshSources() {
    await loadSources(selectedSourceIdRef.current || '');
  }

  async function handleTranscriptImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice('');

    const transcript = transcriptForm.transcript.trim();
    if (!transcript) {
      setNotice('Paste a transcript or chat export before importing.');
      return;
    }

    setImportingTranscript(true);
    try {
      const response = await api.importTranscript({
        title: transcriptForm.title.trim() || 'Imported transcript',
        transcript,
      });

      setStatus(response.status);
      setConnectForm((previous) => syncFormFromStatus(previous, response.status));
      setTargetLanguage(response.status.target_language || 'en');
      setTranscriptForm({
        title: transcriptForm.title.trim() || 'Imported transcript',
        transcript: '',
      });
      setTranscriptFileName('');
      setNotice(`Imported ${response.source.title}.`);
      await loadSources(response.source.id);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    } finally {
      setImportingTranscript(false);
    }
  }

  async function handleTranscriptFileChange(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) {
      return;
    }

    try {
      const text = await file.text();
      const title = file.name.replace(/\.[^.]+$/, '') || 'Imported transcript';
      setTranscriptForm((previous) => ({
        title: previous.title === 'Imported transcript' ? title : previous.title,
        transcript: text,
      }));
      setTranscriptFileName(file.name);
      setNotice(`Loaded ${file.name}. Review the text before importing.`);
    } catch (error) {
      setNotice(makeErrorMessage(error));
    } finally {
      input.value = '';
    }
  }

  function jumpToLatest() {
    const container = feedRef.current;
    if (!container) return;

    shouldStickToBottomRef.current = true;
    setPendingLiveCount(0);
    container.scrollTop = container.scrollHeight;
    isNearBottomRef.current = true;
  }

  const selectedSourceIdVisible = status?.selected_source_id || status?.selected_channel_id || selectedSourceId;
  const selectedSource =
    sources.find((source) => source.id === selectedSourceIdVisible) ?? null;
  const selectedSourceKind = status?.selected_source_kind || selectedSource?.kind || '';
  const selectedSourceKindLabel = selectedSource ? sourceKindLabel(selectedSourceKind) : 'No source selected';
  const activeChatMode = chatContext?.translation_mode || status?.chat_translation_mode || 'auto';
  const activeChatLanguage = chatContext?.dominant_language || status?.chat_dominant_language || 'auto';
  const activeChatAutoTranslate = chatContext?.auto_translate ?? activeChatMode !== 'manual';
  const recentChatLanguages =
    chatContext?.last_detected_languages || status?.chat_last_detected_languages || [];
  const chatModeLabel = providerLabel(activeChatMode, CHAT_MODE_OPTIONS);
  const chatLanguageLabel = providerLabel(activeChatLanguage, LANGUAGE_OPTIONS);
  const recentChatLanguageLabel = recentChatLanguages.length
    ? recentChatLanguages.map((value) => providerLabel(value, LANGUAGE_OPTIONS)).join(', ')
    : 'Waiting for the first detected language.';
  const deferredSearchText = deferredSearch.trim().toLowerCase();
  const visibleSources = deferredSearchText
    ? sources.filter((source) => {
        const haystack = [
          source.title,
          source.username ?? '',
          source.last_message ?? '',
          source.kind,
        ]
          .join(' ')
          .toLowerCase();
        return haystack.includes(deferredSearchText);
    })
    : sources;

  const translationTotals = (metrics?.translation?.totals as Record<string, unknown> | undefined) ?? {};
  const translationMetrics = (metrics?.translation as Record<string, unknown> | undefined) ?? {};
  const translationEvents = Array.isArray(translationMetrics.recent_events)
    ? (translationMetrics.recent_events as Array<Record<string, unknown>>)
    : [];
  const speechMetrics = (metrics?.speech as Record<string, unknown> | undefined) ?? {};
  const speechEvents = Array.isArray(speechMetrics.recent_events)
    ? (speechMetrics.recent_events as Array<Record<string, unknown>>)
    : [];
  const memorySnapshot = (metrics?.memory as Record<string, unknown> | undefined) ?? {};
  const memoryConversations = (memorySnapshot.conversations as Record<string, unknown> | undefined) ?? {};
  const requestCount = toNumber(translationTotals.requests, 0);
  const successCount = toNumber(translationTotals.successes, 0);
  const cacheHits = toNumber(translationTotals.cache_hits, 0);
  const totalCharacters = metrics?.billing?.characters ?? toNumber(translationTotals.characters, 0);
  const billableCharacters =
    metrics?.billing?.billable_characters ?? toNumber(translationTotals.billable_characters, 0);
  const billingRate =
    metrics?.billing?.rate_per_million_chars ?? toNumber(billingSettings.ratePerMillionChars, 12);
  const billingCurrency = metrics?.billing?.currency || billingSettings.currency || 'USD';
  const billingQuota = metrics?.billing?.character_quota ?? toNumber(billingSettings.characterQuota, 0);
  const estimatedCost =
    metrics?.billing?.estimated_cost ?? (billableCharacters / 1_000_000) * billingRate;
  const usagePercent =
    metrics?.billing?.usage_percent ??
    (billingQuota > 0 ? (billableCharacters / billingQuota) * 100 : 0);
  const usageBarWidth = `${Math.max(0, Math.min(100, usagePercent))}%`;
  const successRate = requestCount > 0 ? (successCount / requestCount) * 100 : 0;
  const speechRequestCount = toNumber((speechMetrics.totals as Record<string, unknown> | undefined)?.requests, 0);
  const speechSuccessCount = toNumber((speechMetrics.totals as Record<string, unknown> | undefined)?.successes, 0);
  const speechFailureRate =
    speechRequestCount > 0
      ? (toNumber((speechMetrics.totals as Record<string, unknown> | undefined)?.failures, 0) / speechRequestCount) * 100
      : 0;
  const memoryConversationCount = Object.keys(memoryConversations).length;
  const memoryMessageCount = Object.values(memoryConversations).reduce((sum, entry) => {
    if (!Array.isArray(entry)) return sum;
    return sum + entry.length;
  }, 0);
  const billingPlanLabel =
    BILLING_PLAN_OPTIONS.find((option) => option.value === billingSettings.plan)?.label ??
    billingSettings.plan;
  const billingPlanDescription =
    BILLING_PLAN_OPTIONS.find((option) => option.value === billingSettings.plan)?.description ??
    'Billing controls for this workspace.';
  const billingCycleLabel =
    BILLING_CYCLE_OPTIONS.find((option) => option.value === billingSettings.cycle)?.label ??
    billingSettings.cycle;
  const apiKeyDisplay = billingSettings.apiKey
    ? `${billingSettings.apiKey.slice(0, 10)}...${billingSettings.apiKey.slice(-6)}`
    : metrics?.billing?.has_api_key
      ? 'Stored locally'
      : 'No key generated yet';

  const authLabel =
    authStep === 'code'
      ? 'Verify code'
      : authStep === 'password'
        ? 'Verify password'
        : 'Connect';
  const apiKeyDisplaySafe = billingSettings.apiKey
    ? `${billingSettings.apiKey.slice(0, 10)}...${billingSettings.apiKey.slice(-6)}`
    : metrics?.billing?.has_api_key
      ? 'Stored locally'
      : 'No key generated yet';
  const currentTranslationProvider = providerLabel(developerCatalog.current, TRANSLATION_PROVIDER_OPTIONS);
  const voiceTranscriptLabel = voiceLab.transcription?.provider
    ? `${voiceLab.transcription.provider}${voiceLab.transcription.model ? ` · ${voiceLab.transcription.model}` : ''}`
    : providerLabel(speechSettings.sttProvider, SPEECH_STT_OPTIONS);
  const voiceTtsLabel = providerLabel(speechSettings.ttsProvider, SPEECH_TTS_OPTIONS);
  const providerReadyCount = developerCatalog.translation.filter((item) => Boolean(item.available)).length;
  const voiceRuntimeLabel = voiceLab.transcription?.provider
    ? `${voiceLab.transcription.provider}${voiceLab.transcription.model ? ` | ${voiceLab.transcription.model}` : ''}`
    : providerLabel(speechSettings.sttProvider, SPEECH_STT_OPTIONS);
  const captionMicSupported =
    typeof navigator !== 'undefined' &&
    typeof MediaRecorder !== 'undefined' &&
    Boolean(navigator.mediaDevices?.getUserMedia);

  const renderStudioFeed = (
    entries: LiveTranslationEntry[],
    emptyTitle: string,
    emptyBody: string,
  ) => (
    <div className="live-studio-feed">
      {entries.length > 0 ? (
        entries.map((entry) => {
          const tags = [
            entry.provider,
            `${entry.sourceLanguage || 'auto'} -> ${entry.targetLanguage}`,
            formatConfidenceLabel(entry.confidence),
            entry.dialect && entry.dialect !== 'unknown' ? `Dialect ${entry.dialect}` : '',
            entry.intentType
              ? `${entry.intentType}${entry.emotion ? ` · ${entry.emotion}` : ''}`
              : '',
            entry.safety || '',
          ].filter(Boolean);

          return (
            <article key={entry.id} className={`live-entry live-entry--${entry.status}`}>
              <div className="live-entry__top">
                <span>{studioKindLabel(entry.kind)}</span>
                <span>
                  {typeof entry.latencyMs === 'number'
                    ? `${entry.latencyMs.toFixed(0)} ms`
                    : entry.route || 'queued'}
                </span>
              </div>
              <p className="live-entry__input">{entry.input}</p>
              <p className="live-entry__output">{entry.output || 'Waiting for translation...'}</p>
              {entry.alternatives && entry.alternatives.length > 0 ? (
                <div className="live-entry__alternatives">
                  <span>Alternatives</span>
                  <div className="live-entry__tags">
                    {entry.alternatives.slice(0, 4).map((alternative) => (
                      <span key={alternative} className="live-entry__tag">
                        {alternative}
                      </span>
                    ))}
                  </div>
                </div>
              ) : null}
              <div className="live-entry__meta">
                {tags.map((tag) => (
                  <span key={tag}>{tag}</span>
                ))}
              </div>
              {entry.error ? <div className="live-entry__error">{entry.error}</div> : null}
            </article>
          );
        })
      ) : (
        <div className="empty-state">
          <h3>{emptyTitle}</h3>
          <p>{emptyBody}</p>
        </div>
      )}
    </div>
  );

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-card panel">
          <div className="brand-card__eyebrow">
            <span className="brand-mark" />
            Private conversation translation
          </div>
          <h1>Translate Telegram channels and imported transcripts</h1>
          <p>
            Connect your Telegram account, or paste a transcript to translate a conversation locally.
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
              onClick={handleRefreshSources}
              disabled={loadingSources}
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

          <div className="settings-row">
            <label>
              <span>Translation provider</span>
              <select
                value={translationSettings.provider}
                onChange={(event) => void handleTranslationSettingsChange({ provider: event.target.value })}
              >
                {TRANSLATION_PROVIDER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Style</span>
              <select
                value={translationSettings.style}
                onChange={(event) => void handleTranslationSettingsChange({ style: event.target.value })}
              >
                {TRANSLATION_STYLE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Domain</span>
              <select
                value={translationSettings.domain}
                onChange={(event) => void handleTranslationSettingsChange({ domain: event.target.value })}
              >
                {TRANSLATION_DOMAIN_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Router</span>
              <select
                value={translationSettings.router}
                onChange={(event) => void handleTranslationSettingsChange({ router: event.target.value })}
              >
                {TRANSLATION_ROUTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Quality gate</span>
              <select
                value={translationSettings.qualityGate ? 'on' : 'off'}
                onChange={(event) =>
                  void handleTranslationSettingsChange({ qualityGate: event.target.value === 'on' })
                }
              >
                <option value="off">Off</option>
                <option value="on">On</option>
              </select>
            </label>
            <label>
              <span>Multi-provider</span>
              <select
                value={translationSettings.multiProvider ? 'on' : 'off'}
                onChange={(event) =>
                  void handleTranslationSettingsChange({ multiProvider: event.target.value === 'on' })
                }
              >
                <option value="off">Off</option>
                <option value="on">On</option>
              </select>
            </label>
          </div>

          <div className="status-copy">
            <strong>{status?.message || 'Idle'}</strong>
            {status?.last_error ? <span>{status.last_error}</span> : null}
          </div>
        </section>

        <section className="panel chat-card">
          <div className="panel__header">
            <div>
              <h2>Conversation controls</h2>
              <p>Per-chat bidirectional routing for outgoing and incoming translation.</p>
            </div>
            <button
              type="button"
              className="ghost-button"
              onClick={() => void refreshChatContext(selectedSourceIdVisible, status)}
              disabled={!selectedSourceIdVisible}
            >
              Refresh
            </button>
          </div>

          <div className="status-copy chat-card__summary">
            <strong>{selectedSource?.title || 'Select a conversation to configure it.'}</strong>
            <span>{selectedSourceKindLabel}</span>
            <span>Mode: {chatModeLabel}</span>
            <span>Language: {chatLanguageLabel}</span>
            <span>Auto translate: {activeChatAutoTranslate ? 'Enabled' : 'Disabled'}</span>
            <span>{recentChatLanguageLabel}</span>
          </div>

          <div className="settings-row chat-grid">
            <label>
              <span>Mode</span>
              <select
                value={activeChatMode}
                onChange={(event) => void handleChatModeChange(event.target.value)}
                disabled={!selectedSourceIdVisible || loadingMessages}
              >
                {CHAT_MODE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Chat language</span>
              <select
                value={activeChatLanguage}
                onChange={(event) => void handleChatLanguageChange(event.target.value)}
                disabled={!selectedSourceIdVisible || loadingMessages}
              >
                <option value="auto">Auto detect</option>
                {LANGUAGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <p className="chat-card__note">
            Outgoing messages are translated before sending. Incoming messages learn the chat’s dominant language
            from recent context and can be overridden per conversation.
          </p>
        </section>

        <section className="panel billing-card">
          <div className="panel__header">
            <div>
              <h2>Billing & access</h2>
              <p>Manage plan limits, local API keys, and translated character spend.</p>
              <p className="billing-card__note">{billingPlanDescription}</p>
            </div>
            <div className="billing-card__header">
              <span className="status-pill status-good">{billingPlanLabel}</span>
              <span className="billing-card__cycle">{billingCycleLabel}</span>
            </div>
          </div>

          <div className="billing-summary-grid">
            <article className="billing-summary-card">
              <span>Billable characters</span>
              <strong>{formatCompactNumber(billableCharacters)}</strong>
              <small>{formatCompactNumber(totalCharacters)} processed</small>
            </article>
            <article className="billing-summary-card">
              <span>Projected spend</span>
              <strong>{formatCurrency(estimatedCost, billingCurrency)}</strong>
              <small>{formatCompactNumber(cacheHits)} cache hits saved</small>
            </article>
            <article className="billing-summary-card">
              <span>Quota used</span>
              <strong>{usagePercent.toFixed(1)}%</strong>
              <small>{formatCompactNumber(billingQuota)} character ceiling</small>
            </article>
            <article className="billing-summary-card">
              <span>API key</span>
              <strong>{billingSettings.apiKey ? 'Ready' : 'Not set'}</strong>
              <small>{apiKeyDisplaySafe}</small>
            </article>
          </div>

          <form className="billing-form" onSubmit={handleBillingSettingsSubmit}>
            <div className="settings-row">
              <label>
                <span>Plan</span>
                <select
                  value={billingSettings.plan}
                  onChange={(event) => handleBillingFieldChange('plan', event.target.value)}
                >
                  {BILLING_PLAN_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Cycle</span>
                <select
                  value={billingSettings.cycle}
                  onChange={(event) => handleBillingFieldChange('cycle', event.target.value)}
                >
                  {BILLING_CYCLE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Currency</span>
                <select
                  value={billingSettings.currency}
                  onChange={(event) => handleBillingFieldChange('currency', event.target.value)}
                >
                  {BILLING_CURRENCY_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="settings-row billing-grid">
              <label>
                <span>Rate / 1M chars</span>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={billingSettings.ratePerMillionChars}
                  onChange={(event) =>
                    handleBillingFieldChange('ratePerMillionChars', event.target.value)
                  }
                />
              </label>
              <label>
                <span>Character quota</span>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={billingSettings.characterQuota}
                  onChange={(event) =>
                    handleBillingFieldChange('characterQuota', event.target.value)
                  }
                />
              </label>
              <label>
                <span>Rate limit / min</span>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={billingSettings.rateLimitPerMinute}
                  onChange={(event) =>
                    handleBillingFieldChange('rateLimitPerMinute', event.target.value)
                  }
                />
              </label>
              <label>
                <span>Rate limit / day</span>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={billingSettings.rateLimitPerDay}
                  onChange={(event) =>
                    handleBillingFieldChange('rateLimitPerDay', event.target.value)
                  }
                />
              </label>
            </div>

            <div className="settings-row billing-key-grid">
              <label>
                <span>API key name</span>
                <input
                  type="text"
                  value={billingSettings.apiKeyName}
                  onChange={(event) => handleBillingFieldChange('apiKeyName', event.target.value)}
                  placeholder="Primary API key"
                />
              </label>
              <label>
                <span>API key</span>
                <input
                  type="text"
                  value={billingSettings.apiKey}
                  onChange={(event) => handleBillingFieldChange('apiKey', event.target.value)}
                  placeholder="Generate a key to expose the developer API"
                />
              </label>
            </div>

            <div className="connect-form__actions billing-actions">
              <button type="button" className="secondary-button" onClick={handleGenerateBillingApiKey}>
                Generate key
              </button>
              <button type="submit" className="primary-button">
                Save billing
              </button>
            </div>
          </form>

          <div className="status-copy">
            <strong>
              {formatCurrency(estimatedCost, billingCurrency)} estimated for the current session
            </strong>
            <span>
              {formatCompactNumber(requestCount)} translation requests | {successRate.toFixed(1)}%
              success rate | {billingSettings.apiKey ? 'API key stored locally' : 'API key not yet generated'}
            </span>
          </div>
        </section>

        <section className="panel speech-card">
          <div className="panel__header">
            <div>
              <h2>Speech runtime</h2>
              <p>Configure transcription, synthesis, and Telegram voice replies from one place.</p>
            </div>
            <span className="status-pill status-idle">
              {voiceRuntimeLabel} {'->'} {voiceTtsLabel}
            </span>
          </div>

          <form className="speech-form" onSubmit={handleSpeechSettingsSubmit}>
            <div className="settings-row speech-grid">
              <label>
                <span>STT provider</span>
                <select
                  value={speechSettings.sttProvider}
                  onChange={(event) => handleSpeechFieldChange('sttProvider', event.target.value)}
                >
                  {SPEECH_STT_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>TTS provider</span>
                <select
                  value={speechSettings.ttsProvider}
                  onChange={(event) => handleSpeechFieldChange('ttsProvider', event.target.value)}
                >
                  {SPEECH_TTS_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Whisper model</span>
                <input
                  type="text"
                  value={speechSettings.whisperModel}
                  onChange={(event) => handleSpeechFieldChange('whisperModel', event.target.value)}
                  placeholder="base"
                />
              </label>
              <label>
                <span>OpenAI Whisper</span>
                <input
                  type="text"
                  value={speechSettings.openaiWhisperModel}
                  onChange={(event) => handleSpeechFieldChange('openaiWhisperModel', event.target.value)}
                  placeholder="whisper-1"
                />
              </label>
              <label>
                <span>Coqui TTS model</span>
                <input
                  type="text"
                  value={speechSettings.coquiTtsModel}
                  onChange={(event) => handleSpeechFieldChange('coquiTtsModel', event.target.value)}
                  placeholder="tts_models/en/ljspeech/tacotron2-DDC"
                />
              </label>
              <label>
                <span>Vosk model path</span>
                <input
                  type="text"
                  value={speechSettings.voskModelPath}
                  onChange={(event) => handleSpeechFieldChange('voskModelPath', event.target.value)}
                  placeholder="/models/vosk-small-en"
                />
              </label>
              <label>
                <span>Coqui GPU</span>
                <select
                  value={speechSettings.coquiTtsGpu ? 'on' : 'off'}
                  onChange={(event) => handleSpeechFieldChange('coquiTtsGpu', event.target.value === 'on')}
                >
                  <option value="off">Off</option>
                  <option value="on">On</option>
                </select>
              </label>
              <label>
                <span>Telegram voice reply</span>
                <select
                  value={speechSettings.autoVoiceReply ? 'on' : 'off'}
                  onChange={(event) => handleSpeechFieldChange('autoVoiceReply', event.target.value === 'on')}
                >
                  <option value="off">Off</option>
                  <option value="on">On</option>
                </select>
              </label>
            </div>

            <div className="connect-form__actions speech-actions">
              <button type="submit" className="primary-button">
                Save voice
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setSpeechSettings((previous) => ({
                    ...previous,
                    autoVoiceReply: !previous.autoVoiceReply,
                  }));
                }}
              >
                Toggle reply
              </button>
            </div>
          </form>

          <div className="status-copy">
            <strong>
              {speechRequestCount > 0 ? `${speechRequestCount} speech requests processed` : 'Speech ready'}
            </strong>
            <span>
              {speechSuccessCount} successful | {speechFailureRate.toFixed(1)}% failure rate |{' '}
              {speechSettings.autoVoiceReply ? 'auto-reply enabled' : 'auto-reply disabled'}
            </span>
          </div>
        </section>

        <section className="panel import-card">
          <div className="panel__header">
            <div>
              <h2>Transcript import</h2>
              <p>Paste an exported chat log or interview transcript. One message per line works best.</p>
            </div>
          </div>

          <form className="connect-form import-form" onSubmit={handleTranscriptImport}>
            <label>
              <span>Source title</span>
              <input
                type="text"
                value={transcriptForm.title}
                onChange={(event) => setTranscriptForm((previous) => ({
                  ...previous,
                  title: event.target.value,
                }))}
                placeholder="Imported transcript"
              />
            </label>
            <label>
              <span>Upload transcript file</span>
              <input
                type="file"
                accept=".txt,.md,.vtt,.srt,.json"
                onChange={(event) => void handleTranscriptFileChange(event)}
              />
            </label>
            {transcriptFileName ? (
              <div className="status-copy import-summary">
                <strong>Loaded file</strong>
                <span>{transcriptFileName}</span>
              </div>
            ) : null}
            <label>
              <span>Transcript text</span>
              <textarea
                value={transcriptForm.transcript}
                onChange={(event) => setTranscriptForm((previous) => ({
                  ...previous,
                  transcript: event.target.value,
                }))}
                placeholder={"[09:31] Amina: Hello\n[09:32] Omar: Let's begin"}
                rows={8}
              />
            </label>
            <div className="connect-form__actions">
              <button type="submit" className="primary-button" disabled={importingTranscript}>
                {importingTranscript ? 'Importing...' : 'Import transcript'}
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setTranscriptForm({ title: 'Imported transcript', transcript: '' });
                  setTranscriptFileName('');
                }}
                disabled={importingTranscript}
              >
                Clear
              </button>
            </div>
          </form>
        </section>

        <section className="panel channels-card">
          <div className="panel__header">
            <div>
              <h2>Conversation sources</h2>
              <p>{sources.length} available</p>
            </div>
            <button
              type="button"
              className="ghost-button"
              onClick={handleRefreshSources}
              disabled={loadingSources}
            >
              {loadingSources ? 'Loading...' : 'Reload'}
            </button>
          </div>

          <label className="search-box">
            <span className="sr-only">Search sources</span>
            <input
              type="text"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search sources or previews"
            />
          </label>

          <div className="channels-list">
            {visibleSources.length > 0 ? (
              visibleSources.map((source) => (
                <SourceItem
                  key={source.id}
                  source={source}
                  active={source.id === selectedSourceIdVisible}
                  onSelect={(sourceId) => void selectSource(sourceId, sources)}
                />
              ))
            ) : (
              <div className="empty-state">
                <h3>No sources yet</h3>
                <p>
                  Connect Telegram or import a transcript to start translating conversation history.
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
              {selectedSourceKindLabel}
            </div>
            <h2>{selectedSource?.title || 'Choose a conversation source'}</h2>
            <p>
              Scroll upward to load older messages. Imported transcripts retranslate locally whenever you change the target language.
            </p>
          </div>

          <div className="workspace-header__actions">
            <button
              type="button"
              className="ghost-button"
              onClick={reloadCurrentSource}
              disabled={!selectedSourceId || loadingMessages}
            >
              Reload feed
            </button>
            <div className="workspace-header__meta">
              <span>{messages.length} messages</span>
              <span>{pendingLiveCount > 0 ? `${pendingLiveCount} live` : 'Live'}</span>
              <span>{chatModeLabel}</span>
              <span>{chatLanguageLabel}</span>
            </div>
          </div>
        </header>

        <section className="workspace-dashboard">
          <section className="panel voice-studio-card">
            <div className="panel__header">
              <div>
                <h2>Voice studio</h2>
                <p>Upload a voice note, transcribe it, then emit translated audio with the live provider stack.</p>
              </div>
              <span className="status-pill status-good">
                {voiceLab.fileName ? formatBytes(voiceLab.file?.size || 0) : 'Upload audio'}
              </span>
            </div>

            <form className="voice-form" onSubmit={handleVoiceTranscribe}>
              <div className="settings-row voice-grid">
                <label>
                  <span>Audio file</span>
                  <input
                    type="file"
                    accept="audio/*,.ogg,.opus,.mp3,.m4a,.wav,.flac"
                    onChange={(event) => void handleVoiceFileChange(event)}
                  />
                </label>
                <label>
                  <span>Source language</span>
                  <select
                    value={voiceLab.sourceLanguage}
                    onChange={(event) => handleVoiceFieldChange('sourceLanguage', event.target.value)}
                  >
                    {SOURCE_LANGUAGE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>Target language</span>
                  <select
                    value={voiceLab.targetLanguage}
                    onChange={(event) => handleVoiceFieldChange('targetLanguage', event.target.value)}
                  >
                    {LANGUAGE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>Translation provider</span>
                  <select
                    value={voiceLab.translationProvider}
                    onChange={(event) => handleVoiceFieldChange('translationProvider', event.target.value)}
                  >
                    {TRANSLATION_PROVIDER_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>Style</span>
                  <select
                    value={voiceLab.style}
                    onChange={(event) => handleVoiceFieldChange('style', event.target.value)}
                  >
                    {TRANSLATION_STYLE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>Domain</span>
                  <select
                    value={voiceLab.domain}
                    onChange={(event) => handleVoiceFieldChange('domain', event.target.value)}
                  >
                    {TRANSLATION_DOMAIN_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>Translate text</span>
                  <select
                    value={voiceLab.translate ? 'on' : 'off'}
                    onChange={(event) => handleVoiceFieldChange('translate', event.target.value === 'on')}
                  >
                    <option value="off">Off</option>
                    <option value="on">On</option>
                  </select>
                </label>
                <label>
                  <span>Auto play output</span>
                  <select
                    value={voiceLab.autoSpeak ? 'on' : 'off'}
                    onChange={(event) => handleVoiceFieldChange('autoSpeak', event.target.value === 'on')}
                  >
                    <option value="off">Off</option>
                    <option value="on">On</option>
                  </select>
                </label>
              </div>

              <div className="voice-upload-summary">
                <strong>{voiceLab.fileName || 'No audio selected yet'}</strong>
                <span>
                  {voiceLab.file
                    ? `${voiceLab.file.type || 'audio'} | ${formatBytes(voiceLab.file.size)} | ${speechSettings.sttProvider} -> ${speechSettings.ttsProvider}`
                    : 'Select a Telegram voice note or exported audio file to begin.'}
                </span>
              </div>

              <div className="connect-form__actions voice-actions">
                <button type="submit" className="primary-button" disabled={!voiceLab.file}>
                  Transcribe note
                </button>
                <button type="button" className="secondary-button" onClick={() => void handleVoiceSpeak()}>
                  Speak output
                </button>
                <button type="button" className="ghost-button" onClick={resetVoiceLab}>
                  Clear
                </button>
              </div>
            </form>

            <div className="voice-results-grid">
              <article className="voice-result-card">
                <span>Transcript</span>
                <p>{voiceLab.transcript || 'Awaiting transcription.'}</p>
              </article>
              <article className="voice-result-card">
                <span>Translated text</span>
                <p>{voiceLab.translation?.translated || 'Translation will appear here.'}</p>
              </article>
              <article className="voice-result-card voice-result-card--audio">
                <span>Translated audio</span>
                {voiceLab.outputAudioUrl ? (
                  <audio controls src={voiceLab.outputAudioUrl} />
                ) : (
                  <p>Generated speech will play here after synthesis.</p>
                )}
              </article>
              <article className="voice-result-card">
                <span>Transcription metadata</span>
                <p>
                  {voiceLab.transcription
                    ? `${voiceLab.transcription.provider}${voiceLab.transcription.model ? ` | ${voiceLab.transcription.model}` : ''} | ${voiceLab.transcription.language || 'auto'}`
                    : `${voiceRuntimeLabel} | ${voiceTtsLabel}`}
                </p>
              </article>
            </div>
          </section>

          <section className="panel live-studio-card">
            <div className="panel__header">
              <div>
                <h2>Live translation</h2>
                <p>Push text through the WebSocket translator and keep the conversation stream live.</p>
              </div>
              <span className={`status-pill status-${liveStatusTone(liveStudioStatus)}`}>
                {liveStudioStatus === 'open'
                  ? 'Connected'
                  : liveStudioStatus === 'connecting'
                    ? 'Connecting'
                    : liveStudioStatus === 'error'
                      ? 'Error'
                      : 'Idle'}
              </span>
            </div>

            <form className="live-form" onSubmit={handleLiveStudioSubmit}>
              <label>
                <span>Message</span>
                <textarea
                  value={liveStudioInput}
                  onChange={(event) => setLiveStudioInput(event.target.value)}
                  placeholder="Type a line and send it through the live translation socket."
                  rows={8}
                />
              </label>
              <div className="connect-form__actions live-actions">
                <button type="submit" className="primary-button">
                  Translate live
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setLiveStudioInput('');
                    setLiveStudioEntries([]);
                  }}
                >
                  Clear log
                </button>
              </div>
            </form>

            <div className="status-copy">
              <strong>
                {providerLabel(translationSettings.provider, TRANSLATION_PROVIDER_OPTIONS)} /{' '}
                {targetLanguage.toUpperCase()}
              </strong>
              <span>
                {translationSettings.style} | {translationSettings.domain} |{' '}
                {translationSettings.qualityGate ? 'quality gate on' : 'quality gate off'}
              </span>
            </div>

            {renderStudioFeed(
              liveStudioEntries,
              'No live translations yet',
              'Connect the socket by typing a sentence and sending it through the live console.',
            )}
          </section>

          <section className="panel consensus-card">
            <div className="panel__header">
              <div>
                <h2>Consensus translation</h2>
                <p>Run the same sentence across providers and keep the best candidate plus alternatives.</p>
              </div>
              <span className="status-pill status-idle">Ready</span>
            </div>

            <form className="live-form" onSubmit={handleConsensusSubmit}>
              <label>
                <span>Message</span>
                <textarea
                  value={consensusInput}
                  onChange={(event) => setConsensusInput(event.target.value)}
                  placeholder="Type a sentence to compare provider output."
                  rows={8}
                />
              </label>
              <div className="connect-form__actions live-actions">
                <button type="submit" className="primary-button">
                  Translate by consensus
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setConsensusInput('');
                    setConsensusEntries([]);
                  }}
                >
                  Clear log
                </button>
              </div>
            </form>

            <div className="status-copy">
              <strong>
                {providerLabel(translationSettings.provider, TRANSLATION_PROVIDER_OPTIONS)} consensus
              </strong>
              <span>
                {translationSettings.multiProvider ? 'Multi-provider selection enabled' : 'Single provider with fallback routing'} |{' '}
                {translationSettings.style} | {translationSettings.domain}
              </span>
            </div>

            {renderStudioFeed(
              consensusEntries,
              'No consensus translations yet',
              'Run a sentence through the consensus engine to compare provider output.',
            )}
          </section>

          <section className="panel caption-card">
            <div className="panel__header">
              <div>
                <h2>Live captions</h2>
                <p>Stream text or audio into the subtitle engine and surface translated captions live.</p>
              </div>
              <span className={`status-pill status-${captionRecording ? 'good' : liveStatusTone(captionStatus)}`}>
                {captionRecording
                  ? 'Recording'
                  : captionStatus === 'open'
                    ? 'Connected'
                    : captionStatus === 'connecting'
                      ? 'Connecting'
                      : captionStatus === 'error'
                        ? 'Error'
                        : 'Idle'}
              </span>
            </div>

            <form className="live-form" onSubmit={handleCaptionSubmit}>
              <label>
                <span>Caption text</span>
                <textarea
                  value={captionInput}
                  onChange={(event) => setCaptionInput(event.target.value)}
                  placeholder="Type a subtitle line or attach audio to generate captions."
                  rows={6}
                />
              </label>
              <label className="caption-upload">
                <span>Audio file</span>
                <input type="file" accept="audio/*" onChange={handleCaptionAudioFileChange} />
              </label>
              <div className="caption-mic-controls">
                <button
                  type="button"
                  className={captionRecording ? 'secondary-button' : 'primary-button'}
                  onClick={() => {
                    if (captionRecording) {
                      stopCaptionMicCapture();
                      return;
                    }
                    void startCaptionMicCapture();
                  }}
                  disabled={!captionMicSupported && !captionRecording}
                >
                  {captionRecording ? 'Stop microphone' : 'Start microphone'}
                </button>
                <div className="caption-mic-copy">
                  <strong>
                    {captionRecording
                      ? 'Microphone streaming live'
                      : captionMicSupported
                        ? 'Browser microphone ready'
                        : 'Microphone capture unavailable'}
                  </strong>
                  <span>
                    {captionRecording
                      ? `Live chunks are being streamed with ${providerLabel(speechSettings.sttProvider, SPEECH_STT_OPTIONS)}.`
                      : captionMicSupported
                        ? 'Use your browser microphone to stream live subtitles instead of uploading files.'
                        : 'This browser does not expose microphone streaming APIs.'}
                  </span>
                </div>
              </div>
              <div className="connect-form__actions live-actions">
                <button type="submit" className="primary-button">
                  Stream captions
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setCaptionInput('');
                    setCaptionAudioFile(null);
                    setCaptionEntries([]);
                  }}
                >
                  Clear log
                </button>
              </div>
            </form>

            <div className="status-copy">
              <strong>
                {captionRecording
                  ? `Recording with ${providerLabel(speechSettings.sttProvider, SPEECH_STT_OPTIONS)}`
                  : captionAudioFile
                    ? captionAudioFile.name
                    : 'Text input ready'}
              </strong>
              <span>
                {captionRecording
                  ? 'The live microphone stream is sending short audio chunks to the caption engine.'
                  : captionAudioFile
                    ? `${captionAudioFile.type || 'audio'} | ${formatBytes(captionAudioFile.size)}`
                    : 'Type text, add audio, or start the microphone stream.'}
              </span>
            </div>

            {renderStudioFeed(
              captionEntries,
              'No live captions yet',
              'Send text or an audio file to the caption stream to see translated subtitles here.',
            )}
          </section>

          <section className="panel developer-card">
            <div className="panel__header">
              <div>
                <h2>Provider cockpit</h2>
                <p>Inspect routing, provider availability, latency, and recent speech or translation events.</p>
              </div>
              <button type="button" className="ghost-button" onClick={handleDeveloperRefresh}>
                Refresh catalog
              </button>
            </div>

            <div className="developer-summary-grid">
              <article className="billing-summary-card">
                <span>Translation providers</span>
                <strong>{providerReadyCount} ready</strong>
                <small>Current router: {currentTranslationProvider}</small>
              </article>
              <article className="billing-summary-card">
                <span>Speech requests</span>
                <strong>{formatCompactNumber(speechRequestCount)}</strong>
                <small>
                  {speechSuccessCount} successful | {speechFailureRate.toFixed(1)}% failures
                </small>
              </article>
              <article className="billing-summary-card">
                <span>Conversation memory</span>
                <strong>{formatCompactNumber(memoryConversationCount)}</strong>
                <small>{formatCompactNumber(memoryMessageCount)} cached entries</small>
              </article>
              <article className="billing-summary-card">
                <span>Runtime uptime</span>
                <strong>{metrics?.uptime_seconds ? `${Math.floor(metrics.uptime_seconds)}s` : 'Live'}</strong>
                <small>{formatCompactNumber(cacheHits)} translation cache hits</small>
              </article>
            </div>

            <div className="billing-meter">
              <div className="billing-meter__track">
                <div className="billing-meter__fill" style={{ width: usageBarWidth }} />
              </div>
              <div className="billing-meter__labels">
                <span>{usagePercent.toFixed(1)}% of quota used</span>
                <span>{formatCompactNumber(billableCharacters)} billable characters</span>
              </div>
            </div>

            <div className="provider-catalog-grid">
              <div className="provider-catalog-section">
                <h3>Translation providers</h3>
                <div className="provider-list">
                  {developerCatalog.translation.length > 0 ? (
                    developerCatalog.translation.map((provider) => {
                      const name = String(provider.name || provider.id || 'provider');
                      const available = Boolean(provider.available);
                      const kind = String(provider.kind || 'service');
                      const description = String(provider.description || '');
                      return (
                        <article key={name} className={`provider-card provider-card--${available ? 'ready' : 'muted'}`}>
                          <div className="provider-card__top">
                            <strong>{name}</strong>
                            <span>{available ? 'Ready' : 'Unavailable'}</span>
                          </div>
                          <p>{description}</p>
                          <small>{kind}</small>
                        </article>
                      );
                    })
                  ) : (
                    <div className="empty-state">
                      <h3>No provider catalog</h3>
                      <p>Reload the catalog to inspect translation providers.</p>
                    </div>
                  )}
                </div>
              </div>

              <div className="provider-catalog-section">
                <h3>Speech providers</h3>
                <div className="provider-list provider-list--split">
                  <div className="provider-list-column">
                    <h4>STT</h4>
                    {developerCatalog.speech.stt.length > 0 ? (
                      developerCatalog.speech.stt.map((provider) => {
                        const name = String(provider.name || 'stt');
                        const available = Boolean(provider.available);
                        const description = String(provider.description || '');
                        return (
                          <article key={name} className={`provider-card provider-card--${available ? 'ready' : 'muted'}`}>
                            <div className="provider-card__top">
                              <strong>{name}</strong>
                              <span>{available ? 'Ready' : 'Unavailable'}</span>
                            </div>
                            <p>{description}</p>
                            <small>{String(provider.kind || 'local')}</small>
                          </article>
                        );
                      })
                    ) : (
                      <div className="empty-state">
                        <h3>No STT providers</h3>
                        <p>Reload the catalog to inspect STT availability.</p>
                      </div>
                    )}
                  </div>
                  <div className="provider-list-column">
                    <h4>TTS</h4>
                    {developerCatalog.speech.tts.length > 0 ? (
                      developerCatalog.speech.tts.map((provider) => {
                        const name = String(provider.name || 'tts');
                        const available = Boolean(provider.available);
                        const description = String(provider.description || '');
                        return (
                          <article key={name} className={`provider-card provider-card--${available ? 'ready' : 'muted'}`}>
                            <div className="provider-card__top">
                              <strong>{name}</strong>
                              <span>{available ? 'Ready' : 'Unavailable'}</span>
                            </div>
                            <p>{description}</p>
                            <small>{String(provider.kind || 'remote')}</small>
                          </article>
                        );
                      })
                    ) : (
                      <div className="empty-state">
                        <h3>No TTS providers</h3>
                        <p>Reload the catalog to inspect TTS availability.</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>

            <div className="developer-events-grid">
              <div className="developer-events-column">
                <h3>Recent translation events</h3>
                {translationEvents.length > 0 ? (
                  <div className="event-list">
                    {translationEvents.slice(0, 3).map((event, index) => (
                      <article key={`${String(event.timestamp || index)}-${index}`} className="event-card">
                        <div className="event-card__top">
                          <strong>{String(event.provider || 'provider')}</strong>
                          <span>{String(event.kind || 'translation')}</span>
                        </div>
                        <p>{String(event.requested_provider || event.provider || 'translation')}</p>
                        <small>{String(event.timestamp || '')}</small>
                      </article>
                    ))}
                  </div>
                ) : (
                  <div className="empty-state">
                    <h3>No translation events</h3>
                    <p>Translation metrics will appear after you run the app for a while.</p>
                  </div>
                )}
              </div>
              <div className="developer-events-column">
                <h3>Recent speech events</h3>
                {speechEvents.length > 0 ? (
                  <div className="event-list">
                    {speechEvents.slice(0, 3).map((event, index) => (
                      <article key={`${String(event.timestamp || index)}-${index}`} className="event-card">
                        <div className="event-card__top">
                          <strong>{String(event.provider || 'provider')}</strong>
                          <span>{String(event.kind || 'speech')}</span>
                        </div>
                        <p>{String(event.requested_provider || event.provider || 'speech')}</p>
                        <small>{String(event.timestamp || '')}</small>
                      </article>
                    ))}
                  </div>
                ) : (
                  <div className="empty-state">
                    <h3>No speech events</h3>
                    <p>Speech activity appears after transcription or synthesis runs.</p>
                  </div>
                )}
              </div>
            </div>
          </section>
        </section>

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
                  Choose a source to fetch its history, or paste a transcript to translate line by line.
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

export default ConversationApp;
