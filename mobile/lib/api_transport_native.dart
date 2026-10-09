import 'dart:io';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

// Trust the pilot certificate only for this server. Microsoft/Firebase retain
// their own normal TLS validation. Never accept arbitrary invalid certificates.
Future<http.Response> sendApiRequest(String method, Uri uri,
    Map<String, String> headers, String? body) async {
  final pilot = uri.scheme == 'https' &&
      uri.host == '10.5.25.253' && uri.port == 443;
  final context = SecurityContext(withTrustedRoots: !pilot);
  if (pilot) {
    final data = await rootBundle.load('assets/certs/neam-server.crt');
    context.setTrustedCertificatesBytes(
        data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes));
  }
  final client = IOClient(HttpClient(context: context));
  try {
    final request = http.Request(method, uri)
      ..followRedirects = false
      ..headers.addAll(headers);
    if (body != null) request.body = body;
    Future<http.Response> transmit() async =>
        http.Response.fromStream(await client.send(request));
    return await transmit().timeout(const Duration(seconds: 60));
  } finally {
    client.close();
  }
}
