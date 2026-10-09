import 'dart:js_interop';
import 'browser_bridge.dart';

@JS('neamAuthRestore') external JSPromise<JSString> _restore();
@JS('neamAuthSignIn') external JSPromise<JSString> _signIn();
@JS('neamAuthToken') external JSPromise<JSString> _token(JSBoolean force);
@JS('neamAuthSignOut') external JSPromise<JSString> _signOut();

class AuthSession {
  bool _closed = false;
  Future<bool> restore() async => await browserResult(_restore()) == true;
  Future<void> signIn() async { await browserResult(_signIn()); }
  Future<String> token({bool force = false}) async {
    if (_closed) throw Exception('Войдите снова');
    return await browserResult(_token(force.toJS)) as String;
  }
  void clear() { _closed = true; }
  Future<void> signOut() async { clear(); await browserResult(_signOut()); }
}
