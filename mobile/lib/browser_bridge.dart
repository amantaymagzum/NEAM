import 'dart:convert';
import 'dart:js_interop';

Future<dynamic> browserResult(JSPromise<JSString> promise) async {
  final value = jsonDecode((await promise.toDart).toDart) as Map;
  if (value['ok'] != true) throw Exception(value['error']);
  return value['result'];
}
