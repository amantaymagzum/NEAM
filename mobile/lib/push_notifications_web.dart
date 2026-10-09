import 'dart:convert';
import 'dart:js_interop';
import 'browser_bridge.dart';

@JS('neamPushSubscribe') external JSPromise<JSString> _subscribe(JSBoolean request);
@JS('neamPushStop') external JSPromise<JSString> _stop();
@JS('neamPushListen') external void _listen(JSFunction callback);
@JS('neamPushUnlisten') external void _unlisten();

class PushNotifications {
  static bool ready = false;
  static Future<void> initialize() async {}
}
typedef PushApi = Future<dynamic> Function(String method, String path, [Map<String, dynamic>? body]);

class DevicePush {
  DevicePush(this.call, this.userId, this.open, this.alert);
  final PushApi call;
  final String userId;
  final void Function(int) open;
  final void Function(String, int?) alert;
  bool _closed = false;
  String? _token;
  Future<void>? _registering;
  Future<void> start() async {
    _listen(((JSString payload) {
      final data = jsonDecode(payload.toDart) as Map;
      if (_closed || data['recipient_id'] != userId) return;
      final id = int.tryParse('${data['ticket_id']}');
      if (id == null) return;
      if (data['clicked'] == true) { open(id); }
      else { alert(data['title'] as String? ?? 'Обновление заявки', id); }
    }).toJS);
    await sync();
  }
  Future<void> sync({bool requestPermission = false}) =>
      _registering ??= _sync(requestPermission).whenComplete(() => _registering = null);
  Future<void> _sync(bool request) async {
    if (_closed) return;
    try {
      final subscription = await browserResult(_subscribe(request.toJS));
      if (subscription == null || _closed) return;
      final result = await call('POST', '/devices/web/register',
          Map<String, dynamic>.from(subscription as Map));
      _token = result['token'] as String;
      PushNotifications.ready = true;
      if (request && !_closed) alert('Уведомления включены', null);
    } catch (e) {
      PushNotifications.ready = false;
      if (request && !_closed) alert(e.toString().replaceFirst('Exception: ', ''), null);
    }
  }
  Future<void> stop() async {
    _closed = true;
    _unlisten();
    await _registering;
    if (_token != null) {
      try { await call('POST', '/devices/unregister', {'token': _token}); } catch (_) {}
    }
    try { await browserResult(_stop()); } catch (_) {}
    PushNotifications.ready = false;
  }
}
