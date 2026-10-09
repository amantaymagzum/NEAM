import 'package:flutter_appauth/flutter_appauth.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

class AuthSession {
  static const clientId = '796dbae8-acdf-4e16-8eab-f1ef34e52929';
  static const tenantId = '39db52c9-e31e-42c2-8083-75355b728de3';
  static const redirectUri = 'com.neam.mobile://oauthredirect';
  static const discoveryUrl =
      'https://login.microsoftonline.com/$tenantId/v2.0/.well-known/openid-configuration';
  static const scopes = [
    'openid', 'profile', 'offline_access',
    'api://65a9ea53-3253-4ce2-9f69-9a1f7b30e5a5/access_as_user',
  ];
  final FlutterAppAuth _auth = const FlutterAppAuth();
  static const _refreshKey = 'neam.refresh_token';
  final FlutterSecureStorage _storage = const FlutterSecureStorage();
  String? _accessToken, _refreshToken;
  DateTime? _expires;
  Future<String>? _refreshing;
  bool _closed = false;

  /// Restores the durable Microsoft refresh token. Access tokens remain memory-only.
  /// Returns false when the user has never signed in or the saved token is unusable.
  Future<bool> restore() async {
    if (_closed) return false;
    final saved = await _storage.read(key: _refreshKey);
    if (saved == null || saved.isEmpty) return false;
    _refreshToken = saved;
    try {
      await _refresh();
      return true;
    } catch (_) {
      await _storage.delete(key: _refreshKey);
      _refreshToken = null;
      return false;
    }
  }

  Future<void> signIn() async {
    final result = await _auth.authorizeAndExchangeCode(AuthorizationTokenRequest(
      clientId, redirectUri, discoveryUrl: discoveryUrl, scopes: scopes,
      promptValues: ['select_account'],
    ));
    if (_closed) throw Exception('Сеанс завершён');
    await _accept(result);
  }

  Future<void> _accept(TokenResponse response) async {
    if (response.accessToken == null || response.accessToken!.isEmpty) {
      throw Exception('Microsoft не вернул токен доступа');
    }
    _accessToken = response.accessToken;
    _refreshToken = response.refreshToken ?? _refreshToken;
    if (_refreshToken != null && _refreshToken!.isNotEmpty) {
      await _storage.write(key: _refreshKey, value: _refreshToken);
    }
    _expires = response.accessTokenExpirationDateTime ??
        DateTime.now().add(const Duration(minutes: 5));
  }

  Future<String> token({bool force = false}) async {
    if (_closed || _accessToken == null) throw Exception('Войдите снова');
    if (!force && _expires!.isAfter(DateTime.now().add(const Duration(minutes: 1)))) {
      return _accessToken!;
    }
    return _refreshing ??= _refresh().whenComplete(() => _refreshing = null);
  }

  Future<String> _refresh() async {
    if (_refreshToken == null) throw Exception('Сеанс истёк. Выйдите и войдите снова.');
    try {
      final response = await _auth.token(TokenRequest(clientId, redirectUri,
        discoveryUrl: discoveryUrl, refreshToken: _refreshToken, scopes: scopes));
      if (_closed) throw Exception('Сеанс завершён');
      await _accept(response);
      return _accessToken!;
    } catch (_) {
      throw Exception('Не удалось обновить сеанс. Проверьте интернет или войдите снова.');
    }
  }

  void clear() {
    _closed = true;
    _accessToken = null;
    _refreshToken = null;
    _expires = null;
  }

  Future<void> signOut() async {
    clear();
    await _storage.delete(key: _refreshKey);
  }
}
