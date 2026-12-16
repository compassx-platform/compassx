import { FormEvent, useEffect, useRef, useState } from 'react';
import { Check, CircleAlert, Mic, Pause, X } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { agentRuntimeApi } from '@/modules/agents/agentRuntimeApi';
import { useCurrentWorkspaceSlug, useScopedNavigate } from '@/lib/appNavigation';
import { useWorkspaceSettings } from '@/lib/workspaceSettingsApi';
import { actionLabel, changesData, featurePath, instantPlace, isQuestion, isStopPhrase, type VoiceAction } from './actions';
import { listVoiceTraces, recordVoiceTrace, streamVoicePlan, type VoiceTrace, type VoiceTurnRecord } from './voiceApi';

type Phase = 'idle' | 'listening' | 'thinking' | 'working' | 'paused' | 'error' | 'done';

const VOICE_FAB_CSS = `
.voice-fab {
  position: relative;
  width: 48px;
  height: 48px;
  border: none;
  border-radius: 999px;
  display: grid;
  place-items: center;
  color: white;
  background: #4f46e5;
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.18);
}
.voice-fab-listening { background: #e11d48; }
.voice-fab-thinking {
  background: linear-gradient(110deg, #4f46e5 30%, #c7d2fe 48%, #4f46e5 70%);
  background-size: 220% 100%;
  animation: voice-shimmer 1.1s linear infinite;
}
.voice-fab-working { background: #4f46e5; animation: voice-pulse 1s ease-in-out infinite; }
.voice-fab-paused { background: #d97706; }
.voice-fab-error { background: #dc2626; animation: voice-shake 0.45s linear; }
.voice-fab-done { background: #059669; }
.voice-rings, .voice-rings::after {
  position: absolute;
  inset: -6px;
  border: 2px solid #fb7185;
  border-radius: 999px;
  animation: voice-ring 1.2s ease-out infinite;
  pointer-events: none;
}
.voice-rings::after { content: ""; animation-delay: 0.45s; }
.voice-trace {
  width: 280px;
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--color-bg, #fff);
  border: 1px solid var(--color-border, #e5e7eb);
  color: var(--color-text, #111827);
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12);
  font-size: 0.75rem;
  line-height: 1.35;
}
.voice-trace-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.voice-trace strong { display: block; font-size: 0.8rem; }
.voice-trace-close {
  flex: none;
  width: 20px;
  height: 20px;
  margin: -2px -2px 0 0;
  padding: 0;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--color-text-muted, #6b7280);
  cursor: pointer;
  display: grid;
  place-items: center;
}
.voice-trace-close:hover { background: var(--color-bg-subtle, #f3f4f6); color: var(--color-text, #111827); }
.voice-trace li { margin: 0 0 4px; }
.voice-trace .failed { color: #b42318; }
.voice-caption {
  max-width: 240px;
  padding: 8px 12px;
  border-radius: 999px;
  background: var(--color-bg, #fff);
  border: 1px solid var(--color-border, #e5e7eb);
  color: var(--color-text, #111827);
  font-size: 0.8rem;
  line-height: 1.3;
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.12);
}
@keyframes voice-ring {
  from { transform: scale(0.85); opacity: 0.7; }
  to { transform: scale(1.6); opacity: 0; }
}
@keyframes voice-shimmer { to { background-position: -220% 0; } }
@keyframes voice-pulse { 50% { transform: scale(0.92); } }
@keyframes voice-shake {
  20% { transform: translateX(-4px); }
  40% { transform: translateX(4px); }
  60% { transform: translateX(-3px); }
  80% { transform: translateX(2px); }
}
`;

interface SpeechResultEvent {
  resultIndex: number;
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
}

interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
}

function recognitionCtor(): (new () => SpeechRecognitionLike) | null {
  const host = window as Window & {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  };
  return host.SpeechRecognition || host.webkitSpeechRecognition || null;
}

function platformPath(slug: string | undefined, feature: string): string {
  const path = feature.startsWith('/') ? feature : `/${feature}`;
  return slug ? `/w/${slug}/platform${path}` : `/platform${path}`;
}

export default function VoiceCompanion() {
  const navigate = useNavigate();
  const location = useLocation();
  const workspaceSlug = useCurrentWorkspaceSlug();
  const { data: workspaceSettings } = useWorkspaceSettings(workspaceSlug);
  const goScoped = useScopedNavigate();
  const [phase, setPhase] = useState<Phase>('idle');
  const [statusText, setStatusText] = useState('');
  const [textOpen, setTextOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const [traces, setTraces] = useState<VoiceTrace[]>([]);
  const [traceClosed, setTraceClosed] = useState(false);
  const [traceFor, setTraceFor] = useState('');
  const [history, setHistory] = useState<VoiceTurnRecord[]>([]);
  const boxRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const heldRef = useRef(false);
  const heardRef = useRef('');
  const handledRef = useRef(false);
  const expectEndRef = useRef(false);
  const cancelRef = useRef<AbortController | null>(null);
  const idleTimer = useRef<number | null>(null);
  const phaseRef = useRef<Phase>('idle');
  const restarts = useRef(0);
  const speechAvailable = typeof window !== 'undefined' && recognitionCtor() !== null;

  const show = (label: string) => {
    setStatusText(label);
  };

  const begin = (next: Phase, message?: string) => {
    if (idleTimer.current) window.clearTimeout(idleTimer.current);
    idleTimer.current = null;
    phaseRef.current = next;
    setPhase(next);
    if (message !== undefined) setStatusText(message);
  };

  const settle = (next: 'done' | 'error' | 'paused', message: string) => {
    begin(next, message);
    idleTimer.current = window.setTimeout(() => {
      phaseRef.current = 'idle';
      setPhase('idle');
      setStatusText('');
    }, next === 'error' ? 4200 : 1400);
  };

  const go = (feature: string) => {
    navigate(platformPath(workspaceSlug, feature));
  };

  const runAction = async (action: VoiceAction) => {
    if (action.verb === 'say') {
      show(actionLabel(action));
      return;
    }
    if (action.verb === 'done') {
      settle('done', actionLabel(action) || 'Done');
      return;
    }
    if (action.verb === 'ask') {
      begin('working', 'Asking Nova');
      const created = await agentRuntimeApi.createSession({
        title: action.text.replace(/\s+/g, ' ').slice(0, 72) || 'Voice',
        agent_type: 'nova',
        sandbox_mode: 'new',
        target: 'sandbox',
      });
      sessionStorage.setItem(`agent-runtime-prompt:${created.id}`, action.text);
      go(`/agent-runtime/${created.id}`);
      return;
    }
    const feature = featurePath(action);
    if (!feature) return;
    begin('working', actionLabel(action));
    go(feature);
  };

  const plan = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setStatusText('');
    setTraceFor(trimmed);
    setTraceClosed(false);
    setTraces([]);
    if (isStopPhrase(trimmed)) {
      cancelRef.current?.abort();
      settle('paused', 'Paused');
      return;
    }
    const place = instantPlace(trimmed);
    if (!place && changesData(trimmed)) {
      const detail = 'Refused before a model call. Voice does not change data.';
      setTraces([{ step: 'model', status: 'skipped', detail, model: '' }]);
      void recordVoiceTrace(trimmed, location.pathname, detail, [], true).then(() => listVoiceTraces().then(setHistory).catch(() => undefined)).catch(() => undefined);
      settle('error', 'Voice can open pages and ask questions. It does not change data.');
      return;
    }
    if (isQuestion(trimmed)) {
      const detail = 'Question. No planner model was called.';
      setTraces([{ step: 'model', status: 'skipped', detail, model: '' }]);
      void recordVoiceTrace(trimmed, location.pathname, detail, ['ask']).then(() => listVoiceTraces().then(setHistory).catch(() => undefined)).catch(() => undefined);
      await runAction({ verb: 'ask', place: '', kind: '', id: '', title: '', path: '', text: trimmed });
      settle('done', 'Done');
      return;
    }
    if (place) {
      const detail = 'Navigation phrase. No model was called.';
      setTraces([{ step: 'model', status: 'skipped', detail, model: '' }]);
      void recordVoiceTrace(trimmed, location.pathname, detail, ['go']).then(() => listVoiceTraces().then(setHistory).catch(() => undefined)).catch(() => undefined);
      begin('working', 'Opening');
      await runAction({ verb: 'go', place, kind: '', id: '', title: '', path: '', text: '' });
      settle('done', 'Done');
      return;
    }
    begin('thinking', 'Thinking');
    const controller = new AbortController();
    cancelRef.current = controller;
    try {
      await streamVoicePlan(trimmed, location.pathname, document.title, controller.signal, async (action) => {
        if (controller.signal.aborted) return;
        await runAction(action);
      }, (trace) => {
        setTraces((current) => [...current, trace]);
      });
      if (phaseRef.current === 'thinking' || phaseRef.current === 'working') settle('done', 'Done');
      listVoiceTraces().then(setHistory).catch(() => undefined);
    } catch (err) {
      if (controller.signal.aborted) {
        settle('paused', 'Paused');
        return;
      }
      settle('error', err instanceof Error ? err.message : 'Voice could not plan that.');
    }
  };

  const speechError = (code: string) => {
    if (code === 'not-allowed') return 'Allow the microphone for this site, then try again.';
    if (code === 'audio-capture') return 'No microphone was found.';
    if (code === 'network') return 'The browser speech service could not be reached. Check the network and try again.';
    if (code === 'service-not-allowed') return 'Speech recognition is blocked in this browser.';
    return 'The microphone could not transcribe that.';
  };

  const finishUtterance = () => {
    if (!heldRef.current) return;
    heldRef.current = false;
    expectEndRef.current = true;
    const recognition = recognitionRef.current;
    if (!recognition) {
      const text = heardRef.current.trim();
      if (!handledRef.current && text) void plan(text);
      else if (!handledRef.current) settle('error', 'No speech was heard. Click the microphone, speak, then click it again.');
      return;
    }
    try {
      recognition.stop();
    } catch {
      recognitionRef.current = null;
    }
  };

  const startTalking = () => {
    const Ctor = recognitionCtor();
    if (!Ctor) {
      settle('error', 'This browser cannot transcribe speech. Type the command instead.');
      return;
    }
    if (heldRef.current) {
      finishUtterance();
      return;
    }
    heldRef.current = true;
    handledRef.current = false;
    expectEndRef.current = false;
    restarts.current = 0;
    heardRef.current = '';
    begin('listening', 'Listening');
    const openRecognition = () => {
      if (!heldRef.current || expectEndRef.current) return;
      const recognition = new Ctor();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = navigator.language || 'en-US';
      recognition.onresult = (event) => {
        let text = '';
        for (let index = 0; index < event.results.length; index += 1) {
          text += `${event.results[index][0].transcript} `;
        }
        text = text.trim();
        if (!text) return;
        heardRef.current = text;
        show(text);
        if (isStopPhrase(text)) {
          handledRef.current = true;
          cancelRef.current?.abort();
          finishUtterance();
          settle('paused', 'Paused');
          return;
        }
        const place = instantPlace(text);
        if (place) {
          handledRef.current = true;
          begin('working', 'Opening');
          void runAction({ verb: 'go', place, kind: '', id: '', title: '', path: '', text: '' }).then(() => settle('done', 'Done'));
          finishUtterance();
        }
      };
      recognition.onerror = (event) => {
        if (event.error === 'aborted' || event.error === 'no-speech') return;
        heldRef.current = false;
        expectEndRef.current = true;
        settle('error', speechError(event.error || ''));
      };
      recognition.onend = () => {
        if (recognitionRef.current === recognition) recognitionRef.current = null;
        if (heldRef.current && !expectEndRef.current && !handledRef.current) {
          restarts.current += 1;
          if (restarts.current > 4) {
            heldRef.current = false;
            settle('error', 'Speech recognition stopped. Click the microphone and try again.');
            return;
          }
          window.setTimeout(openRecognition, 200);
          return;
        }
        if (!expectEndRef.current) return;
        expectEndRef.current = false;
        if (handledRef.current) {
          if (phaseRef.current === 'listening') begin('idle', '');
          return;
        }
        const text = heardRef.current.trim();
        if (text) void plan(text);
        else settle('error', 'No speech was heard. Click the microphone, speak, then click it again.');
      };
      recognitionRef.current = recognition;
      try {
        recognition.start();
      } catch {
        heldRef.current = false;
        settle('error', 'The microphone could not start.');
      }
    };
    if (!navigator.mediaDevices?.getUserMedia) {
      openRecognition();
      return;
    }
    navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
      stream.getTracks().forEach((track) => track.stop());
      if (!heldRef.current) return;
      openRecognition();
    }).catch(() => {
      heldRef.current = false;
      settle('error', 'Allow the microphone for this site, then try again.');
    });
  };

  const startTalkingRef = useRef(startTalking);
  const finishUtteranceRef = useRef(finishUtterance);
  startTalkingRef.current = startTalking;
  finishUtteranceRef.current = finishUtterance;

  useEffect(() => {
    listVoiceTraces().then(setHistory).catch(() => undefined);
    return () => {
      if (idleTimer.current) window.clearTimeout(idleTimer.current);
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        heldRef.current = false;
        recognitionRef.current?.abort();
        cancelRef.current?.abort();
        settle('paused', 'Paused');
        return;
      }
      if (event.code !== 'Space' || !event.ctrlKey || !event.shiftKey || event.repeat) return;
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return;
      event.preventDefault();
      startTalkingRef.current();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      recognitionRef.current?.abort();
      cancelRef.current?.abort();
    };
  }, []);

  const caption = phase === 'listening'
    ? (statusText && statusText !== 'Listening' ? statusText : 'Listening')
    : phase === 'thinking'
      ? (statusText || 'Thinking')
      : phase === 'working'
        ? (statusText || 'Working')
        : phase === 'paused'
          ? 'Paused'
          : phase === 'done'
            ? (statusText || 'Done')
            : phase === 'error'
              ? (statusText || 'Something went wrong.')
              : '';
  const label = phase === 'working' || phase === 'thinking'
    ? 'Stop voice'
    : phase === 'listening'
      ? 'Stop and transcribe'
      : phase === 'error'
        ? caption
        : speechAvailable
          ? 'Click to talk'
          : 'Voice is unavailable in this browser';

  const closeText = () => {
    if (boxRef.current?.contains(document.activeElement)) return;
    setTextOpen(false);
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setDraft('');
    setTextOpen(false);
    void plan(text);
  };

  if (workspaceSettings?.voice_enabled === false) return null;

  return (
    <>
      <style>{VOICE_FAB_CSS}</style>
      <div
        ref={boxRef}
        data-testid="voice-companion"
        onMouseEnter={() => setTextOpen(true)}
        onMouseLeave={closeText}
        style={{
          position: 'fixed',
          right: 20,
          bottom: 20,
          zIndex: 40,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-end',
          gap: 8,
        }}
      >
        {!traceClosed && (traces.length > 0 || history.length > 0) && (
          <section className="voice-trace" aria-label="Voice trace">
            <div className="voice-trace-head">
              <strong>{(traces.length ? traceFor : history[0]?.utterance) || 'Voice trace'}</strong>
              <button
                type="button"
                className="voice-trace-close"
                aria-label="Close voice trace"
                onClick={() => setTraceClosed(true)}
              >
                <X size={14} />
              </button>
            </div>
            <ul style={{ margin: 0, paddingLeft: 16 }}>
              {(traces.length ? traces : history[0]?.steps || []).map((trace, index) => (
                <li key={`${trace.step}-${index}`} className={trace.status === 'failed' ? 'failed' : undefined}>
                  {trace.model ? `${trace.model} · ` : ''}{trace.status}. {trace.detail}
                </li>
              ))}
            </ul>
            <button
              type="button"
              onClick={() => goScoped('/voice-traces')}
              style={{ marginTop: 8, padding: 0, border: 'none', background: 'transparent', color: 'var(--color-primary, #4f46e5)', cursor: 'pointer', fontSize: '0.75rem' }}
            >
              All traces
            </button>
            {history.length > 0 && (
              <div style={{ marginTop: 8, color: 'var(--color-text-muted, #6b7280)' }}>
                {history.slice(0, 5).map((turn) => (
                  <div key={turn.id}>{turn.outcome} · {turn.model_status} · {turn.utterance}</div>
                ))}
              </div>
            )}
          </section>
        )}
        {caption && (
          <div className="voice-caption" role={phase === 'error' ? 'alert' : 'status'}>
            {caption}
          </div>
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        {textOpen && (
          <form onSubmit={onSubmit}>
            <input
              aria-label="Type a command"
              data-testid="voice-command"
              value={draft}
              placeholder="Type a command"
              onChange={(event) => setDraft(event.target.value)}
              onBlur={(event) => {
                const next = event.relatedTarget;
                if (next instanceof Node && boxRef.current?.contains(next)) return;
                setTextOpen(false);
              }}
              style={{
                width: 220,
                height: 48,
                border: '1px solid var(--color-border)',
                borderRadius: 999,
                padding: '0 14px',
                background: 'var(--color-bg)',
                color: 'var(--color-text)',
                fontSize: '0.84rem',
                boxShadow: '0 6px 16px rgba(0, 0, 0, 0.12)',
              }}
            />
          </form>
        )}
        <button
          type="button"
          aria-label={label}
          title={label}
          disabled={!speechAvailable && phase !== 'working' && phase !== 'thinking'}
          className={`voice-fab voice-fab-${phase}`}
          onClick={(event) => {
            event.preventDefault();
            if (phase === 'working' || phase === 'thinking') {
              cancelRef.current?.abort();
              settle('paused', 'Paused');
              return;
            }
            startTalking();
          }}
          style={{ cursor: speechAvailable || phase === 'working' || phase === 'thinking' ? 'pointer' : 'default' }}
        >
          {phase === 'listening' && <span className="voice-rings" aria-hidden="true" />}
          {phase === 'paused' ? <Pause size={18} /> : phase === 'error' ? <CircleAlert size={20} /> : phase === 'done' ? <Check size={20} /> : <Mic size={20} />}
        </button>
        </div>
      </div>
    </>
  );
}
