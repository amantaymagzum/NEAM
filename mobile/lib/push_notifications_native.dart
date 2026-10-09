import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';

class PushNotifications {
  static bool ready = false;
  static RemoteMessage? pending;
  static final taps = StreamController<RemoteMessage>.broadcast();
  static Future<void> initialize() async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) return;
    try {
      await Firebase.initializeApp();
      ready = true;
      FirebaseMessaging.onMessageOpenedApp.listen((message) {
        pending = message;
        taps.add(message);
      });
      pending = await FirebaseMessaging.instance.getInitialMessage();
    } catch (_) {
      ready = false; // Login and tickets remain available if Firebase setup fails.
    }
  }
}

typedef PushApi = Future<dynamic> Function(String method, String path, [Map<String, dynamic>? body]);

class DevicePush {
  DevicePush(this.call, this.userId, this.open, this.alert);
  final PushApi call;
  final String userId;
  final void Function(int) open;
  final void Function(String, int?) alert;
  StreamSubscription<String>? _tokenSub;
  StreamSubscription<RemoteMessage>? _messageSub, _tapSub;
  String? _token;
  bool _closed = false;
  Future<void>? _registering;

  Future<void> start() async {
    if (!PushNotifications.ready) return;
    _tapSub = PushNotifications.taps.stream.listen(_tap);
    _messageSub = FirebaseMessaging.onMessage.listen((message) {
      if (!_closed && message.data['recipient_id'] == userId) {
        alert(message.notification?.title ?? 'Обновление заявки',
              int.tryParse(message.data['ticket_id'] ?? ''));
      }
    });
    _tokenSub = FirebaseMessaging.instance.onTokenRefresh.listen((_) => sync());
    final pending = PushNotifications.pending;
    if (pending != null) _tap(pending);
    await sync(requestPermission: true);
  }

  void _tap(RemoteMessage message) {
    if (_closed) return;
    PushNotifications.pending = null;
    final id = int.tryParse(message.data['ticket_id'] ?? '');
    if (message.data['recipient_id'] == userId && id != null) open(id);
  }

  Future<void> sync({bool requestPermission = false}) =>
      _registering ??= _sync(requestPermission).whenComplete(() => _registering = null);

  Future<void> _sync(bool requestPermission) async {
    if (_closed || !PushNotifications.ready) return;
    try {
      final settings = requestPermission
          ? await FirebaseMessaging.instance.requestPermission()
          : await FirebaseMessaging.instance.getNotificationSettings();
      if (settings.authorizationStatus == AuthorizationStatus.denied) {
        if (requestPermission) alert('Уведомления запрещены. Их можно включить в настройках Android.', null);
        return;
      }
      final token = await FirebaseMessaging.instance.getToken();
      if (token == null || _closed) return;
      _token = token;
      final result = await call('POST', '/devices/register', {'token': token});
      if (!_closed && requestPermission && result['push_configured'] != true) {
        alert('Телефон зарегистрирован. На сервере ещё нужно настроить Firebase.', null);
      }
    } catch (_) {
      if (!_closed) alert('Не удалось подключить уведомления. Проверьте интернет и Google Play Services.', null);
    }
  }

  Future<void> stop() async {
    _closed = true;
    await _tokenSub?.cancel();
    await _messageSub?.cancel();
    await _tapSub?.cancel();
    // Wait for a registration already in flight before removing its binding.
    await _registering;
    if (!PushNotifications.ready) return;
    try {
      final token = _token ?? await FirebaseMessaging.instance.getToken();
      if (token != null) await call('POST', '/devices/unregister', {'token': token});
    } catch (_) {
      // Invalidating FCM's token also prevents future deliveries when API is offline.
    }
    try { await FirebaseMessaging.instance.deleteToken(); } catch (_) {}
    PushNotifications.pending = null;
  }
}
