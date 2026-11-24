import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:visionnav_app/services/speech_recognition_service.dart';
import 'package:visionnav_app/services/tts_service.dart';

String normalizeCommand(String text) => text
    .toLowerCase()
    .replaceAll(RegExp(r'[^a-z0-9 ]'), ' ')
    .replaceAll(RegExp(r'\s+'), ' ')
    .trim();

/// Spoken confirmations for yes / walk-to-stop prompts.
bool isAffirmativeCommand(String command) {
  final c = normalizeCommand(command);
  if (c.isEmpty) return false;
  const exact = {
    'yes',
    'yeah',
    'yep',
    'yup',
    'ok',
    'okay',
    'sure',
    'confirm',
    'continue',
    'go',
    'start',
    'walk',
  };
  if (exact.contains(c)) return true;
  if (RegExp(r'\b(yes|yeah|yep|yup|ok|okay|sure)\b').hasMatch(c)) {
    return true;
  }
  if (c.contains('walk to mapped') ||
      c.contains('walk to the mapped') ||
      c.contains('mapped stop') ||
      c.contains('walking directions') ||
      c.contains('start walking')) {
    return true;
  }
  return false;
}

/// Spoken refusals for yes / no prompts.
bool isNegativeCommand(String command) {
  final c = normalizeCommand(command);
  if (c.isEmpty) return false;
  const exact = {'no', 'nope', 'nah', 'cancel', 'stop', 'dont', 'do not'};
  if (exact.contains(c)) return true;
  if (RegExp(r'\b(no|nope|nah)\b').hasMatch(c)) return true;
  if (c.startsWith('no ')) return true;
  if (c.contains('do not walk') || c.contains('dont walk')) return true;
  return false;
}

bool isGlobalVoiceCommand(String command) => const {
  'open home',
  'home',
  'go home',
  'open vision',
  'open camera',
  'camera',
  'scan bus',
  'open visionnav',
  'open vision nav',
  'open vision nav app',
  'open visionnav app',
  'open the vision nav app',
  'launch vision nav',
  'launch vision nav app',
  'add location',
  'open gps',
  'open navigation',
  'navigation',
  'open settings',
  'settings',
  'open help',
  'help',
  'plan a bus trip',
  'plan bus trip',
  'go back',
  'back',
  'cancel',
  'end bus trip',
  'screen commands',
  'read help',
  'voice help',
  'what can i say',
  'stop listening',
  'pause voice commands',
  'find backend',
  'find server',
  'discover backend',
  'auto find backend',
}.contains(command);

int? spokenNumber(String value) {
  const numbers = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5};
  return numbers[value] ?? int.tryParse(value);
}

String routeVoiceKey(String value) => normalizeCommand(value)
    .replaceAll(' ', '')
    .replaceAllMapped(
      RegExp(r'\d+'),
      (match) => int.parse(match[0]!).toString(),
    );

typedef VoiceHandler = Future<bool> Function(String command);

/// One foreground command listener. Destination entry temporarily owns the same
/// recognizer. Speech playback cancels recognition before audio starts.
class VoiceCommands extends ChangeNotifier with WidgetsBindingObserver {
  static final shared = VoiceCommands();
  VoiceCommands({SpeechToTextService? speech, FlutterTtsService? tts})
    : speech = speech ?? SpeechToTextService.shared,
      tts = tts ?? FlutterTtsService.shared;
  final SpeechToTextService speech;
  final FlutterTtsService tts;
  final Map<Object, VoiceHandler> _handlers = {};
  final Set<Object> _holds = {};
  StreamSubscription<String>? _results;
  StreamSubscription<String>? _failures;
  Timer? _timer;
  bool enabled = false;
  bool _foreground = true;
  bool _busy = false;
  bool _starting = false;
  Completer<void>? _listenDone;
  bool _discard = false;
  bool _arming = false;
  bool _confirming = false;
  Timer? _retryListen;
  String status = 'Voice commands off';

  void register(Object owner, VoiceHandler handler) =>
      _handlers[owner] = handler;
  void unregister(Object owner) => _handlers.remove(owner);

  Future<void> start({bool announce = true}) async {
    if (enabled) return;
    enabled = true;
    WidgetsBinding.instance.addObserver(this);
    tts.beforeSpeak = _beforeSpeech;
    _foreground =
        WidgetsBinding.instance.lifecycleState == null ||
        WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed;
    _results = speech.finalResults.listen(_onResult);
    // Never kill the whole voice session for STT errors — retry the mic instead.
    // The old "Speech recognition is unavailable…" announcement was firing after
    // trip-offer TTS and blocked spoken yes/no.
    _failures = speech.failures.listen((error) {
      debugPrint('Speech failure (retrying): $error');
      if (!enabled || _confirming) return;
      status = 'Mic interrupted, retrying…';
      notifyListeners();
      _scheduleListenRetry();
    });
    status = 'Starting voice commands';
    notifyListeners();
    try {
      await speech.initialize();
      if (!enabled) return;
      _timer = Timer.periodic(
        const Duration(milliseconds: 800),
        (_) => _listen(),
      );
      if (announce) {
        await say(
          'VisionNav is open. Say add location, open home, plan a bus trip, or voice help.',
        );
      }
    } catch (_) {
      await stop();
      status =
          'Speech unavailable. Check microphone permission and tap Resume voice.';
      notifyListeners();
    }
  }

  Future<void> stop() async {
    enabled = false;
    _arming = false;
    _confirming = false;
    _retryListen?.cancel();
    _retryListen = null;
    _timer?.cancel();
    _timer = null;
    await _failures?.cancel();
    _failures = null;
    await _results?.cancel();
    _results = null;
    await speech.cancelListening();
    WidgetsBinding.instance.removeObserver(this);
    tts.beforeSpeak = null;
    status = 'Voice commands off';
    notifyListeners();
  }

  Future<void> hold(Object owner) async {
    _holds.add(owner);
    await _listenDone?.future;
    await speech.cancelListening();
  }

  void release(Object owner) => _holds.remove(owner);

  Future<void> _beforeSpeech() async {
    // Destination prompts already stop their own recognition.
    if (_holds.isNotEmpty) return;
    _discard = true;
    await speech.cancelListening();
    _discard = false;
  }

  Future<void> say(String text) => tts.speakAndWait(text);

  /// Dedicated yes/no capture after a trip offer (same actions as the buttons).
  ///
  /// Holds the global command loop, waits for TTS/audio focus to clear, then
  /// keeps the mic open for [timeout] (default 15s). Returns `true` / `false`
  /// for yes/no, or `null` if nothing usable was heard.
  Future<bool?> listenForYesNo({
    Duration timeout = const Duration(seconds: 15),
    Duration settle = const Duration(milliseconds: 1600),
  }) async {
    if (!_foreground) return null;
    // Quietly re-enable if a prior STT glitch stopped the loop.
    if (!enabled) {
      try {
        await start(announce: false);
      } catch (_) {
        return null;
      }
    }
    final owner = Object();
    _confirming = true;
    _arming = true;
    await hold(owner);
    StreamSubscription<String>? local;
    try {
      var waits = 0;
      while (tts.isSpeaking && waits < 80) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
        waits++;
      }
      await Future<void>.delayed(settle);

      final answer = Completer<bool?>();
      void consider(String words) {
        final command = normalizeCommand(words);
        if (command.isEmpty || answer.isCompleted) return;
        if (isAffirmativeCommand(command)) {
          answer.complete(true);
        } else if (isNegativeCommand(command)) {
          answer.complete(false);
        }
      }

      // Partials + finals: short "yes"/"no" often never arrive as a clean final.
      local = speech.textStream.listen(consider);
      final finals = speech.finalResults.listen(consider);

      status = 'Listening for yes or no (about ${timeout.inSeconds} seconds)';
      notifyListeners();

      final deadline = DateTime.now().add(timeout);
      while (!answer.isCompleted && DateTime.now().isBefore(deadline)) {
        if (!_foreground) break;
        if (!speech.isListening && !tts.isSpeaking) {
          try {
            await speech.cancelListening();
            await Future<void>.delayed(const Duration(milliseconds: 350));
            await speech.startListening();
          } catch (error) {
            debugPrint('Yes/no listen start failed: $error');
            await Future<void>.delayed(const Duration(milliseconds: 900));
          }
        }
        await Future.any<void>([
          answer.future.then((_) {}),
          Future<void>.delayed(const Duration(milliseconds: 400)),
        ]);
      }

      await finals.cancel();
      if (answer.isCompleted) return await answer.future;
      return null;
    } finally {
      await local?.cancel();
      await speech.cancelListening();
      release(owner);
      _confirming = false;
      _arming = false;
      if (enabled && _foreground) {
        status = 'Listening for a command';
        notifyListeners();
        _scheduleListenRetry();
      }
    }
  }

  /// After a spoken prompt, reopen the mic for ~15s (general commands).
  Future<void> armListen({
    Duration afterBusy = const Duration(milliseconds: 200),
    Duration settle = const Duration(milliseconds: 1500),
  }) async {
    if (_confirming) return;
    _arming = true;
    try {
      final deadline = DateTime.now().add(const Duration(seconds: 12));
      while (_busy && DateTime.now().isBefore(deadline)) {
        await Future<void>.delayed(afterBusy);
      }
      var waits = 0;
      while (tts.isSpeaking && waits < 60) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
        waits++;
      }
      await Future<void>.delayed(settle);
      if (!enabled ||
          !_foreground ||
          _holds.isNotEmpty ||
          tts.isSpeaking ||
          _confirming) {
        return;
      }
      try {
        await speech.cancelListening();
        await Future<void>.delayed(const Duration(milliseconds: 400));
        if (!enabled || !_foreground || tts.isSpeaking || _confirming) return;
        await _listen(force: true);
        if (!(enabled && speech.isListening)) {
          _scheduleListenRetry();
        }
      } catch (_) {
        _scheduleListenRetry();
      }
    } finally {
      _arming = false;
    }
  }

  void _scheduleListenRetry() {
    _retryListen?.cancel();
    if (!enabled || !_foreground || _confirming) return;
    _retryListen = Timer(const Duration(milliseconds: 1200), () {
      if (!enabled || !_foreground || _busy || tts.isSpeaking || _confirming) {
        return;
      }
      unawaited(_listen(force: true));
    });
  }

  Future<void> _listen({bool force = false}) async {
    if (!enabled ||
        !_foreground ||
        _busy ||
        _starting ||
        _holds.isNotEmpty ||
        tts.isSpeaking ||
        speech.isListening ||
        _confirming) {
      return;
    }
    // Periodic timer yields while armListen owns the restart after TTS.
    if (_arming && !force) return;
    _starting = true;
    _listenDone = Completer<void>();
    try {
      await speech.startListening();
      if (!enabled ||
          !_foreground ||
          _holds.isNotEmpty ||
          tts.isSpeaking ||
          _confirming) {
        await speech.cancelListening();
        return;
      }
      status = 'Listening for a command';
      notifyListeners();
    } catch (error) {
      debugPrint('Listen start failed: $error');
      if (error is SpeechUnavailableException) {
        await stop();
        status = 'Speech unavailable. Tap Resume voice to retry.';
        notifyListeners();
      } else {
        status = 'Mic busy, retrying listen…';
        notifyListeners();
        _scheduleListenRetry();
      }
    } finally {
      _starting = false;
      _listenDone?.complete();
      _listenDone = null;
    }
  }

  Future<void> _onResult(String words) async {
    if (!enabled ||
        !_foreground ||
        _busy ||
        _discard ||
        _holds.isNotEmpty ||
        _confirming ||
        tts.isSpeaking) {
      return;
    }
    _busy = true;
    await speech.cancelListening();
    if (!enabled || !_foreground) {
      _busy = false;
      return;
    }
    final command = normalizeCommand(words);
    // Do not display transcripts: a settings command may contain a secret.
    status = 'Processing voice command';
    notifyListeners();
    try {
      if (command == 'stop listening' || command == 'pause voice commands') {
        await say('Voice commands paused. Use Resume voice to listen again.');
        await stop();
        return;
      }
      if (await dispatch(words)) return;
      await say(
        'Command not recognized. Say voice help for available commands.',
      );
    } catch (_) {
      await say(
        'That action could not finish. Please try again or use the touch control.',
      );
    } finally {
      _busy = false;
    }
  }

  Future<bool> dispatch(String words) async {
    for (final handler in _handlers.values.toList().reversed) {
      if (await handler(words.trim())) return true;
    }
    return false;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (!_foreground) unawaited(speech.cancelListening());
  }
}
