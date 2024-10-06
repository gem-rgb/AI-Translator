export interface TelegramStatus {
  state: string;
  message: string;
  last_error: string;
  connected: boolean;
  authorized: boolean;
  api_id: string;
  api_hash: string;
  session_name: string;
  phone: string;
  target_language: string;
  translation_provider?: string;
  translation_style?: string;
  translation_domain?: string;
  translation_router?: string;
  translation_mode?: string;
  conversation_memory_size?: number;
  translation_quality_gate?: boolean;
  translation_multi_provider?: boolean;
  page_size: number;
  channels_count: number;
  sources_count?: number;
  selected_channel_id: string;
  selected_source_id?: string;
  selected_channel_title: string;
  selected_source_kind?: string;
  channels_loaded: boolean;
  speech_stt_provider?: string;
  speech_tts_provider?: string;
  telegram_auto_voice_reply?: boolean;
  chat_dominant_language?: string;
  chat_translation_mode?: string;
  chat_last_detected_languages?: string[];
  cache_size?: number;
  has_openai_api_key?: boolean;
  has_deepl_api_key?: boolean;
  billing_plan?: string;
  billing_cycle?: string;
  billing_currency?: string;
  billing_rate_per_million_chars?: number;
  billing_character_quota?: number;
  billing_api_key_name?: string;
  billing_api_key?: string;
  rate_limit_per_minute?: number;
  rate_limit_per_day?: number;
  whisper_model?: string;
  openai_translation_model?: string;
  openai_whisper_model?: string;
  coqui_tts_model?: string;
  coqui_tts_gpu?: boolean;
  vosk_model_path?: string;
}

export interface ChatContextResponse {
  chat_id: string;
  dominant_language: string;
  last_detected_languages: string[];
  translation_mode: string;
  auto_translate: boolean;
  language_counts?: Record<string, number>;
  message_count?: number;
  updated_at?: string;
}

export interface ChannelSummary {
  id: string;
  title: string;
  username: string | null;
  kind: string;
  last_message: string;
  last_message_id: number | null;
  created_at?: string;
}

export interface MessageRecord {
  id: number;
  channel_id: string;
  channel_title: string;
  username: string | null;
  speaker?: string | null;
  timestamp_label?: string | null;
  date: string;
  original_text: string;
  translated_text: string;
  source_lang: string;
  target_lang: string;
  was_translated: boolean;
  filter_reason: string | null;
  content_kind?: string | null;
  media_kind?: string | null;
  audio_filename?: string | null;
  transcription_provider?: string | null;
  transcription_model?: string | null;
  transcribed_text?: string | null;
  segments?: Array<Record<string, unknown>> | null;
  detected_lang?: string | null;
  confidence?: number | null;
}

export interface ConnectRequest {
  api_id: number;
  api_hash: string;
  session_name: string;
  phone: string;
}

export interface CodeRequest {
  code: string;
}

export interface PasswordRequest {
  password: string;
}

export interface ChannelSelectResponse {
  channel: ChannelSummary;
  status: TelegramStatus;
}

export interface ChannelsResponse {
  channels: ChannelSummary[];
  status: TelegramStatus;
}

export interface MessagesResponse {
  messages: MessageRecord[];
  has_more: boolean;
  channel: ChannelSummary;
}

export interface SettingsRequest {
  target_language?: string;
  translation_provider?: string;
  translation_style?: string;
  translation_domain?: string;
  translation_router?: string;
  translation_mode?: string;
  translation_multi_provider?: boolean;
  translation_quality_gate?: boolean;
  conversation_memory_size?: number;
  cache_size?: number;
  openai_api_key?: string;
  openai_translation_model?: string;
  deepl_api_key?: string;
  billing_plan?: string;
  billing_cycle?: string;
  billing_currency?: string;
  billing_rate_per_million_chars?: number;
  billing_character_quota?: number;
  billing_api_key_name?: string;
  billing_api_key?: string;
  rate_limit_per_minute?: number;
  rate_limit_per_day?: number;
  speech_stt_provider?: string;
  speech_tts_provider?: string;
  whisper_model?: string;
  openai_whisper_model?: string;
  coqui_tts_model?: string;
  coqui_tts_gpu?: boolean;
  vosk_model_path?: string;
  telegram_auto_voice_reply?: boolean;
  page_size?: number;
}

export interface SettingsResponse {
  target_language: string;
  translation_provider?: string;
  translation_style?: string;
  translation_domain?: string;
  translation_router?: string;
  translation_mode?: string;
  translation_multi_provider?: boolean;
  translation_quality_gate?: boolean;
  conversation_memory_size?: number;
  cache_size?: number;
  has_openai_api_key?: boolean;
  has_deepl_api_key?: boolean;
  billing_plan?: string;
  billing_cycle?: string;
  billing_currency?: string;
  billing_rate_per_million_chars?: number;
  billing_character_quota?: number;
  billing_api_key_name?: string;
  billing_api_key?: string;
  rate_limit_per_minute?: number;
  rate_limit_per_day?: number;
  speech_stt_provider?: string;
  speech_tts_provider?: string;
  whisper_model?: string;
  openai_translation_model?: string;
  openai_whisper_model?: string;
  coqui_tts_model?: string;
  coqui_tts_gpu?: boolean;
  vosk_model_path?: string;
  telegram_auto_voice_reply?: boolean;
  page_size: number;
}

export interface ProviderCatalogResponse {
  providers: string[];
  translation: Array<Record<string, unknown>>;
  speech: {
    stt: Array<Record<string, unknown>>;
    tts: Array<Record<string, unknown>>;
  };
  current: string;
}

export interface TranscriptImportRequest {
  title: string;
  transcript: string;
}

export interface TranscriptImportResponse {
  source: ChannelSummary;
  status: TelegramStatus;
}

export interface LiveEvent {
  event: string;
  message: MessageRecord;
}

export interface TranslationRequest {
  text: string;
  source_lang?: string;
  target_lang?: string;
  style?: string;
  domain?: string;
  provider?: string;
  conversation_id?: string;
  realtime?: boolean;
  use_memory?: boolean;
  quality_gate?: boolean;
  reference_id?: string;
}

export type TranslateRequest = TranslationRequest;

export interface TranslationResult {
  original: string;
  translated: string;
  source_lang: string;
  target_lang: string;
  id?: number;
  channel_id?: string;
  channel_title?: string;
  username?: string | null;
  speaker?: string | null;
  timestamp_label?: string | null;
  date?: string;
  provider?: string;
  route?: string;
  style?: string;
  domain?: string;
  conversation_id?: string | null;
  was_translated?: boolean;
  filter_reason?: string | null;
  memory_used?: boolean;
  from_cache?: boolean;
  quality_gate?: boolean;
  latency_ms?: number;
  provider_candidates?: Array<Record<string, unknown>>;
  provider_errors?: Array<Record<string, unknown>>;
  metadata?: Record<string, unknown>;
  detected_lang?: string;
  confidence?: number;
  needs_translation?: boolean;
  direction?: string;
  route_decision?: Record<string, unknown>;
  chat_context?: Record<string, unknown>;
  intent?: Record<string, unknown>;
  dialect?: string;
  cultural_filter?: Record<string, unknown>;
}

export interface TranscribeRequest {
  audio_base64: string;
  filename?: string;
  provider?: string;
  language?: string;
  translate?: boolean;
  target_lang?: string;
  style?: string;
  domain?: string;
  conversation_id?: string;
  translation_provider?: string;
}

export interface TranscriptionResult {
  text: string;
  transcript: string;
  provider: string;
  language?: string | null;
  model?: string | null;
  filename?: string | null;
  segments?: Array<Record<string, unknown>>;
  metadata?: Record<string, unknown>;
  translation?: TranslationResult;
}

export interface DetectRequest {
  text: string;
  user_lang: string;
  direction?: 'incoming' | 'outgoing';
}

export interface DetectResponse {
  detected_lang: string;
  confidence: number;
  needs_translation: boolean;
  direction: 'incoming' | 'outgoing';
  user_lang: string;
  mixed_language?: boolean;
  reason?: string;
  signals?: string[];
  text_length?: number;
}

export interface BidirectionalTranslateRequest {
  text?: string;
  chat_id?: string;
  user_lang: string;
  direction: 'incoming' | 'outgoing';
  source_lang?: string;
  target_lang?: string;
  provider?: string;
  style?: string;
  domain?: string;
  realtime?: boolean;
  use_memory?: boolean;
  quality_gate?: boolean;
  send?: boolean;
  voice?: boolean;
  audio_base64?: string;
  filename?: string;
  speech_stt_provider?: string;
  speech_tts_provider?: string;
  tts_voice?: string;
  translation_mode?: string;
  metadata?: Record<string, unknown>;
}

export interface BidirectionalTranslateResponse extends TranslationResult {
  bidirectional?: boolean;
  chat_id?: string | null;
  user_lang?: string;
  detected_lang?: string;
  confidence?: number;
  needs_translation?: boolean;
  direction?: string;
  route_decision?: Record<string, unknown>;
  chat_context?: Record<string, unknown>;
  transcription?: TranscriptionResult;
  speech?: Record<string, unknown> | null;
  speech_audio_base64?: string | null;
}

export interface ConsensusTranslateRequest {
  text: string;
  chat_id?: string | null;
  user_lang?: string;
  source_lang?: string;
  target_lang?: string;
  provider?: string;
  style?: string;
  domain?: string;
  preferred_providers?: string[];
  offline?: boolean;
  use_memory?: boolean;
  quality_gate?: boolean;
  metadata?: Record<string, unknown>;
}

export interface ConsensusTranslateResponse {
  translation: string;
  translated: string;
  confidence: number;
  alternatives: string[];
  provider: string;
  source_lang?: string;
  target_lang?: string;
  dialect?: string;
  intent?: Record<string, unknown>;
  safety?: Record<string, unknown>;
  memory_hit?: boolean;
  offline_mode?: boolean;
  candidates?: Array<Record<string, unknown>>;
  chat_id?: string | null;
  user_lang?: string;
}

export interface LiveCaptionFrame {
  sequence: number;
  transcript: string;
  translation: ConsensusTranslateResponse | Record<string, unknown> | null;
  intent: Record<string, unknown>;
  dialect: string;
  safety: Record<string, unknown>;
  transcription: TranscriptionResult | Record<string, unknown>;
}

export interface BillingSummary {
  plan: string;
  cycle: string;
  currency: string;
  rate_per_million_chars: number;
  character_quota: number;
  characters: number;
  billable_characters: number;
  estimated_cost: number;
  usage_percent: number;
  api_key_name: string;
  has_api_key: boolean;
  rate_limit_per_minute: number;
  rate_limit_per_day: number;
}

export interface SpeakRequest {
  text: string;
  target_lang?: string;
  provider?: string;
  voice?: string;
  style?: string;
  domain?: string;
}

export interface MetricsResponse {
  translation: Record<string, unknown>;
  memory: Record<string, unknown>;
  speech: Record<string, unknown>;
  billing: BillingSummary;
  providers: {
    translation: Array<Record<string, unknown>>;
    speech: Record<string, unknown>;
  };
  uptime_seconds: number | null;
}
