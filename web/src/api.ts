import type {
  ChannelSelectResponse,
  ChannelsResponse,
  ChatContextResponse,
  CodeRequest,
  ConnectRequest,
  BidirectionalTranslateRequest,
  BidirectionalTranslateResponse,
  ConsensusTranslateRequest,
  ConsensusTranslateResponse,
  DetectRequest,
  DetectResponse,
  LiveCaptionFrame,
  LiveEvent,
  MessageRecord,
  MessagesResponse,
  MetricsResponse,
  PasswordRequest,
  ProviderCatalogResponse,
  SpeakRequest,
  SettingsRequest,
  SettingsResponse,
  TranslateRequest,
  TranslationResult,
  TranscriptImportRequest,
  TranscriptImportResponse,
  TranscribeRequest,
  TranscriptionResult,
  TelegramStatus,
} from './types';

type JsonRecord = Record<string, unknown>;

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const text = await response.text();
      const body = text ? JSON.parse(text) as JsonRecord : {};
      if (typeof body.detail === 'string') {
        detail = body.detail;
      }
    } catch {
      detail = `Request failed with status ${response.status}`;
    }
    throw new Error(detail);
  }

  return response.json() as Promise<T>;
}

export const api = {
  status: () => requestJson<TelegramStatus>('/api/status'),
  connect: (payload: ConnectRequest) =>
    requestJson<TelegramStatus>('/api/telegram/connect', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  requestCode: (phone: string) =>
    requestJson<TelegramStatus>('/api/telegram/request-code', {
      method: 'POST',
      body: JSON.stringify({ phone }),
    }),
  confirmCode: (payload: CodeRequest) =>
    requestJson<TelegramStatus>('/api/telegram/confirm-code', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  confirmPassword: (payload: PasswordRequest) =>
    requestJson<TelegramStatus>('/api/telegram/confirm-password', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  disconnect: () =>
    requestJson<TelegramStatus>('/api/telegram/disconnect', {
      method: 'POST',
    }),
  detect: (payload: DetectRequest) =>
    requestJson<DetectResponse>('/api/detect', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  translate: (payload: TranslateRequest) =>
    requestJson<TranslationResult>('/api/translate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  translateBidirectional: (payload: BidirectionalTranslateRequest) =>
    requestJson<BidirectionalTranslateResponse>('/api/translate/bidirectional', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  translateConsensus: (payload: ConsensusTranslateRequest) =>
    requestJson<ConsensusTranslateResponse>('/api/translate/consensus', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  channels: () => requestJson<ChannelsResponse>('/api/sources'),
  sources: () => requestJson<ChannelsResponse>('/api/sources'),
  selectChannel: (channelId: string) =>
    requestJson<ChannelSelectResponse>('/api/sources/select', {
      method: 'POST',
      body: JSON.stringify({ channel_id: channelId }),
    }),
  importTranscript: (payload: TranscriptImportRequest) =>
    requestJson<TranscriptImportResponse>('/api/transcripts/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  providers: () => requestJson<ProviderCatalogResponse>('/api/providers'),
  transcribe: (payload: TranscribeRequest) =>
    requestJson<TranscriptionResult>('/api/transcribe', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  speak: async (payload: SpeakRequest) => {
    const response = await fetch('/api/speak', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      let detail = `Request failed with status ${response.status}`;
      try {
        const body = await response.json() as JsonRecord;
        if (typeof body.detail === 'string') {
          detail = body.detail;
        }
      } catch {
        detail = `Request failed with status ${response.status}`;
      }
      throw new Error(detail);
    }

    return response.blob();
  },
  messages: (channelId: string, limit?: number, beforeId?: number) => {
    const params = new URLSearchParams();
    params.set('channel_id', channelId);
    if (typeof limit === 'number') {
      params.set('limit', String(limit));
    }
    if (typeof beforeId === 'number') {
      params.set('before_id', String(beforeId));
    }
    return requestJson<MessagesResponse>(`/api/messages?${params.toString()}`);
  },
  settings: (payload: SettingsRequest) =>
    requestJson<SettingsResponse>('/api/settings', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  metrics: () => requestJson<MetricsResponse>('/api/metrics'),
  liveUrl: (channelId: string) => `/api/live?channel_id=${encodeURIComponent(channelId)}`,
  liveTranslateUrl: () => '/ws/live-translate',
  liveBidirectionalTranslateUrl: () => '/ws/live-translate',
  liveCaptionsUrl: () => '/ws/live-captions',
  chatContext: (chatId: string) => requestJson<ChatContextResponse>(`/api/chats/${encodeURIComponent(chatId)}/context`),
  chatMode: (chatId: string, mode: string) =>
    requestJson<ChatContextResponse>(`/api/chats/${encodeURIComponent(chatId)}/mode`, {
      method: 'POST',
      body: JSON.stringify({ mode }),
    }),
  chatLanguage: (chatId: string, language: string) =>
    requestJson<ChatContextResponse>(`/api/chats/${encodeURIComponent(chatId)}/language`, {
      method: 'POST',
      body: JSON.stringify({ language }),
    }),
  chatAuto: (chatId: string, enabled: boolean) =>
    requestJson<ChatContextResponse>(`/api/chats/${encodeURIComponent(chatId)}/auto`, {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),
};

export type {
  ChannelSelectResponse,
  ChannelsResponse,
  LiveEvent,
  MessageRecord,
  MessagesResponse,
  MetricsResponse,
  SpeakRequest,
  BidirectionalTranslateRequest,
  BidirectionalTranslateResponse,
  ConsensusTranslateRequest,
  ConsensusTranslateResponse,
  DetectRequest,
  DetectResponse,
  LiveCaptionFrame,
  ProviderCatalogResponse,
  TelegramStatus,
  TranslateRequest,
  TranslationResult,
  TranscribeRequest,
  TranscriptionResult,
};
