import 'package:http/http.dart' as http;

Future<http.Response> sendApiRequest(String method, Uri uri,
    Map<String, String> headers, String? body) async {
  final client = http.Client();
  try {
    final request = http.Request(method, uri)..headers.addAll(headers);
    if (body != null) request.body = body;
    return await http.Response.fromStream(await client.send(request))
        .timeout(const Duration(seconds: 60));
  } finally { client.close(); }
}
