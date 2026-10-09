import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:image_picker/image_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:flutter_appauth/flutter_appauth.dart';
import 'auth_session.dart';
import 'push_notifications.dart';
import 'api_transport.dart';

const apiBase = String.fromEnvironment(
  'NEAM_API',
  defaultValue: 'http://10.0.2.2:8000',
);
typedef Json = Map<String, dynamic>;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await PushNotifications.initialize();
  runApp(const NeamApp());
}

class NeamApp extends StatelessWidget {
  const NeamApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'NEAM • Поддержка',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      useMaterial3: true,
      colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF087F8C)),
      scaffoldBackgroundColor: const Color(0xFFF5F7FA),
      inputDecorationTheme: const InputDecorationTheme(
        border: OutlineInputBorder(),
      ),
    ),
    home: const ProfileScreen(),
  );
}

class Api {
  final AuthSession session;
  Api(this.session);
  Future<dynamic> call(String method, String path, [Json? body]) async {
    final uri = kIsWeb ? Uri.base.resolve(path) : Uri.parse('$apiBase$path');
    // Plain HTTP is allowed only for the local Android emulator pilot.
    if (uri.scheme != 'https' &&
        !(uri.scheme == 'http' &&
            ['10.0.2.2', '127.0.0.1', 'localhost'].contains(uri.host))) {
      throw Exception('Для подключения к серверу на телефоне нужен HTTPS');
    }
    final headers = <String, String>{
      'Content-Type': 'application/json',
      'Authorization': 'Bearer ${await session.token()}',
    };
    Future<http.Response> send() => sendApiRequest(
      method,
      uri,
      headers,
      method == 'POST' ? jsonEncode(body ?? {}) : null,
    ).timeout(const Duration(seconds: 60));
    var response = await send();
    if (response.statusCode == 401) {
      headers['Authorization'] = 'Bearer ${await session.token(force: true)}';
      response = await send();
    }
    dynamic value;
    try {
      value = jsonDecode(utf8.decode(response.bodyBytes));
    } catch (_) {
      throw Exception(
        'Сервер вернул неожиданный ответ (${response.statusCode})',
      );
    }
    if (response.statusCode >= 400) {
      final detail = value is Map ? value['detail'] : null;
      throw Exception(detail is String ? detail : 'Проверьте заполнение полей');
    }
    return value;
  }

  Future<List<Json>> list(String path) async =>
      (await call('GET', path) as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();
}

String message(Object e) => e is TimeoutException
    ? 'Сервер не ответил. Проверьте подключение.'
    : e.toString().replaceFirst('Exception: ', '');
void notice(BuildContext context, String text) =>
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
String departmentName(dynamic value) =>
    value == 'tech' ? 'Техперсонал' : 'IT-отдел';
String statusName(String status) => switch (status) {
  'new' => 'Новая',
  'in_progress' => 'В работе',
  'closed' => 'Закрыта',
  _ => status,
};
String dateLabel(dynamic raw) {
  final parsed = DateTime.tryParse(raw?.toString() ?? '');
  if (parsed == null) return '—';
  // Display school time consistently even if the emulator is in another timezone.
  final date = parsed.toUtc().add(const Duration(hours: 5));
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(date.day)}.${two(date.month)}.${date.year} • ${two(date.hour)}:${two(date.minute)}';
}

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});
  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  bool busy = false;
  bool checkedSavedSession = false;
  String? error;
  @override
  void initState() {
    super.initState();
    _restoreSavedSession();
  }

  Future<void> _restoreSavedSession() async {
    final session = AuthSession();
    setState(() => busy = true);
    try {
      if (await session.restore()) {
        await _openDesk(session);
      }
    } catch (e) {
      if (mounted) setState(() => error = message(e));
    } finally {
      if (mounted)
        setState(() {
          checkedSavedSession = true;
          busy = false;
        });
    }
  }

  Future<void> _openDesk(AuthSession session) async {
    final api = Api(session);
    try {
      final user = Map<String, dynamic>.from(
        await api.call('GET', '/me') as Map,
      );
      if (!mounted) return;
      await Navigator.push(
        context,
        MaterialPageRoute<void>(
          builder: (_) => DeskScreen(user: user, api: api, session: session),
        ),
      );
    } catch (_) {
      rethrow;
    }
  }

  Future<void> signIn() async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    final session = AuthSession();
    try {
      await session.signIn();
      await _openDesk(session);
    } on FlutterAppAuthUserCancelledException {
      // Closing the Microsoft login window is a normal cancellation.
    } catch (e) {
      if (mounted) setState(() => error = message(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: ListView(
              children: [
                const SizedBox(height: 32),
                const Icon(
                  Icons.support_agent_rounded,
                  size: 64,
                  color: Color(0xFF087F8C),
                ),
                const SizedBox(height: 16),
                Text(
                  'NEAM',
                  style: Theme.of(context).textTheme.headlineLarge,
                  textAlign: TextAlign.center,
                ),
                const Text(
                  'Школьная техподдержка',
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 24),
                const Card(
                  child: Padding(
                    padding: EdgeInsets.all(16),
                    child: Text(
                      'Войдите школьной учётной записью Microsoft, чтобы отправить заявку или открыть очередь своего отдела.',
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                if (error != null) ...[
                  SelectableText(error!),
                  const SizedBox(height: 16),
                ],
                FilledButton.icon(
                  onPressed: busy ? null : signIn,
                  icon: const Icon(Icons.login),
                  label: Text(busy ? 'Входим…' : 'Войти через Microsoft'),
                ),
                if (!busy && error != null)
                  TextButton(
                    onPressed: _restoreSavedSession,
                    child: const Text('Повторить подключение'),
                  ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

class DeskScreen extends StatefulWidget {
  final Json user;
  final Api api;
  final AuthSession session;
  const DeskScreen({
    super.key,
    required this.user,
    required this.api,
    required this.session,
  });
  @override
  State<DeskScreen> createState() => _DeskScreenState();
}

class _DeskScreenState extends State<DeskScreen> with WidgetsBindingObserver {
  late final Api api;
  late final DevicePush push;
  bool leaving = false, canLeave = false;
  Timer? timer;
  Future<void>? loading;
  List<Json> tickets = [], statistics = [];
  Set<int>? knownIds;
  bool firstLoad = true;
  String? error;
  int tab = 0;
  String filter = 'new';
  bool get isStaff => ['it', 'tech'].contains(widget.user['role']);
  @override
  void initState() {
    super.initState();
    api = widget.api;
    push = DevicePush(
      api.call,
      widget.user['id'],
      (id) {
        if (mounted && !leaving) openTicket(id);
      },
      (text, id) {
        if (!mounted || leaving) return;
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(text),
            action: id == null
                ? null
                : SnackBarAction(
                    label: 'Открыть',
                    onPressed: () => openTicket(id),
                  ),
          ),
        );
        refresh();
      },
    );
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) push.start();
    });
    if (!isStaff) filter = 'all';
    WidgetsBinding.instance.addObserver(this);
    refresh();
    startTimer();
  }

  void startTimer() {
    timer?.cancel();
    timer = Timer.periodic(const Duration(seconds: 10), (_) => refresh());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && !leaving) {
      refresh();
      startTimer();
      push.sync();
    } else {
      timer?.cancel();
    }
  }

  @override
  void dispose() {
    timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> leave() async {
    if (leaving) return;
    setState(() => leaving = true);
    timer?.cancel();
    await push.stop();
    await widget.session.signOut();
    if (!mounted) return;
    setState(() => canLeave = true);
    await WidgetsBinding.instance.endOfFrame;
    if (mounted) Navigator.pop(context);
  }

  Future<void> refresh() =>
      loading ??= fetch().whenComplete(() => loading = null);
  Future<void> fetch() async {
    try {
      final results = await Future.wait([
        api.list('/tickets'),
        if (isStaff) api.list('/stats'),
      ]);
      if (!mounted) return;
      final next = results[0];
      final ids = next.map((t) => t['id'] as int).toSet();
      final newIds = knownIds == null ? <int>{} : ids.difference(knownIds!);
      final newTickets = next.where((t) => newIds.contains(t['id'])).toList();
      final old = {for (final t in tickets) t['id']: t['status']};
      final changed = next
          .where((t) => old.containsKey(t['id']) && old[t['id']] != t['status'])
          .toList();
      setState(() {
        tickets = next;
        if (isStaff) statistics = results[1];
        knownIds = ids;
        firstLoad = false;
        error = null;
      });
      if (!PushNotifications.ready && isStaff && newTickets.isNotEmpty) {
        final t = newTickets.first;
        notice(
          context,
          newTickets.length == 1
              ? 'Новая заявка ${t['number']} • кабинет ${t['room']}'
              : 'Новых заявок: ${newTickets.length}',
        );
      } else if (!PushNotifications.ready && !isStaff && changed.isNotEmpty) {
        notice(
          context,
          '${changed.first['number']}: ${statusName(changed.first['status'])}',
        );
      }
    } catch (e) {
      if (mounted)
        setState(() {
          error = message(e);
          firstLoad = false;
        });
    }
  }

  Future<void> openTicket(int id) async {
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => TicketScreen(api: api, user: widget.user, id: id),
      ),
    );
    if (mounted) await refresh();
  }

  Future<void> createTicket() async {
    final created = await Navigator.push<Json>(
      context,
      MaterialPageRoute<Json>(builder: (_) => CreateScreen(api: api)),
    );
    if (!mounted || created == null) return;
    notice(context, 'Заявка ${created['number']} отправлена');
    await refresh();
  }

  @override
  Widget build(BuildContext context) {
    final mine = tab == 1 && isStaff;
    final source = mine
        ? tickets.where((t) => t['assignee_id'] == widget.user['id']).toList()
        : tickets;
    final visible = source
        .where((t) => filter == 'all' || t['status'] == filter)
        .toList();
    return PopScope(
      canPop: canLeave,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) leave();
      },
      child: Scaffold(
        appBar: AppBar(
          title: const Text('NEAM'),
          actions: [
            if (kIsWeb)
              IconButton(
                tooltip: 'Включить уведомления',
                onPressed: () => push.sync(requestPermission: true),
                icon: const Icon(Icons.notifications_outlined),
              ),
            IconButton(
              tooltip: 'Обновить',
              onPressed: refresh,
              icon: const Icon(Icons.refresh),
            ),
            IconButton(
              tooltip: 'Выйти из NEAM',
              onPressed: leaving ? null : leave,
              icon: const Icon(Icons.logout),
            ),
          ],
        ),
        floatingActionButton: FloatingActionButton.extended(
          onPressed: createTicket,
          icon: const Icon(Icons.add),
          label: const Text('Новая заявка'),
        ),
        bottomNavigationBar: isStaff
            ? NavigationBar(
                selectedIndex: tab,
                onDestinationSelected: (value) {
                  setState(() {
                    tab = value;
                    filter = value == 0 ? 'new' : 'all';
                  });
                  refresh();
                },
                destinations: const [
                  NavigationDestination(
                    icon: Icon(Icons.inbox_outlined),
                    label: 'Очередь',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.assignment_ind_outlined),
                    label: 'Мои заявки',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.bar_chart),
                    label: 'Статистика',
                  ),
                ],
              )
            : null,
        body: firstLoad
            ? const Center(child: CircularProgressIndicator())
            : RefreshIndicator(
                onRefresh: refresh,
                child: ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 110),
                  children: [
                    Text(
                      widget.user['name'],
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      isStaff
                          ? departmentName(widget.user['role'])
                          : 'Мои обращения',
                      style: const TextStyle(color: Colors.black54),
                    ),
                    if (error != null)
                      Card(
                        color: Colors.orange.shade50,
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Text('Не удалось обновить данные: $error'),
                        ),
                      ),
                    const SizedBox(height: 20),
                    if (isStaff && tab == 2) ...[
                      Text(
                        'Работа команды',
                        style: Theme.of(context).textTheme.headlineSmall,
                      ),
                      const Text(
                        'За всё время • закрытые заявки учитываются за исполнителем',
                      ),
                      const SizedBox(height: 12),
                      ...statistics.map(
                        (s) => Card(
                          child: Padding(
                            padding: const EdgeInsets.all(18),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  s['name'],
                                  style: Theme.of(
                                    context,
                                  ).textTheme.titleMedium,
                                ),
                                const SizedBox(height: 12),
                                Row(
                                  children: [
                                    Expanded(
                                      child: Text(
                                        'В работе: ${s['in_progress']}',
                                      ),
                                    ),
                                    Expanded(
                                      child: Text(
                                        'Закрыто: ${s['closed']}',
                                        style: const TextStyle(
                                          fontWeight: FontWeight.bold,
                                          color: Color(0xFF087F8C),
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ] else ...[
                      Text(
                        mine
                            ? 'Мои заявки'
                            : isStaff
                            ? 'Очередь заявок'
                            : 'Заявки',
                        style: Theme.of(context).textTheme.headlineSmall,
                      ),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 8,
                        runSpacing: 4,
                        children: ['all', if (!mine) 'new', 'in_progress', 'closed']
                            .map(
                              (s) => ChoiceChip(
                                label: Text(
                                  '${s == 'all' ? 'Все' : statusName(s)} (${s == 'all' ? source.length : source.where((t) => t['status'] == s).length})',
                                ),
                                selected: filter == s,
                                onSelected: (_) => setState(() => filter = s),
                              ),
                            )
                            .toList(),
                      ),
                      const SizedBox(height: 12),
                      if (visible.isEmpty)
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 40),
                          child: Column(
                            children: [
                              const Icon(
                                Icons.task_alt,
                                size: 48,
                                color: Colors.grey,
                              ),
                              const SizedBox(height: 12),
                              Text(
                                error == null
                                    ? 'Здесь пока нет заявок'
                                    : 'Данные пока недоступны',
                              ),
                            ],
                          ),
                        ),
                      ...visible.map(
                        (t) => TicketCard(
                          ticket: t,
                          onTap: () => openTicket(t['id']),
                        ),
                      ),
                    ],
                    if (isStaff)
                      const Padding(
                        padding: EdgeInsets.only(top: 16),
                        child: Text(
                          'Новые заявки проверяются каждые 10 секунд, пока приложение открыто.',
                          style: TextStyle(fontSize: 12, color: Colors.black54),
                        ),
                      ),
                  ],
                ),
              ),
      ),
    );
  }
}

class StatusPill extends StatelessWidget {
  final String status;
  const StatusPill(this.status, {super.key});
  @override
  Widget build(BuildContext context) {
    final color = status == 'closed'
        ? Colors.green
        : status == 'in_progress'
        ? Colors.blue
        : Colors.orange;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: color.shade50,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Text(
        statusName(status),
        style: TextStyle(
          color: color.shade800,
          fontSize: 12,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}

class TicketCard extends StatelessWidget {
  final Json ticket;
  final VoidCallback onTap;
  const TicketCard({super.key, required this.ticket, required this.onTap});
  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.only(bottom: 12),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    ticket['number'],
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
                StatusPill(ticket['status']),
              ],
            ),
            const SizedBox(height: 12),
            Text(
              departmentName(ticket['department']),
              style: const TextStyle(color: Color(0xFF087F8C)),
            ),
            Text(
              'Кабинет ${ticket['room']}',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Text(
              ticket['description'],
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
            ),
            const SizedBox(height: 12),
            Text(
              ticket['requester_name'],
              style: const TextStyle(color: Colors.black54),
            ),
            if (ticket['assignee_name'] != null)
              Text(
                'Исполнитель: ${ticket['assignee_name']}',
                style: const TextStyle(color: Color(0xFF087F8C)),
              ),
            Text(
              '${dateLabel(ticket['created_at'])} • Астана',
              style: const TextStyle(fontSize: 12, color: Colors.black54),
            ),
          ],
        ),
      ),
    ),
  );
}

class CreateScreen extends StatefulWidget {
  final Api api;
  const CreateScreen({super.key, required this.api});
  @override
  State<CreateScreen> createState() => _CreateScreenState();
}

class _CreateScreenState extends State<CreateScreen> {
  final form = GlobalKey<FormState>();
  final room = TextEditingController(), description = TextEditingController();
  bool busy = false;
  String department = 'it';
  List<Uint8List> selectedPhotos = [];
  @override
  void dispose() {
    room.dispose();
    description.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (busy || !form.currentState!.validate()) return;
    setState(() => busy = true);
    try {
      final value = Map<String, dynamic>.from(
        await widget.api.call('POST', '/tickets', {
              'room': room.text.trim(),
              'description': description.text.trim(),
              'department': department,
              'photos': selectedPhotos
                  .map((p) => {'data': base64Encode(p)})
                  .toList(),
            })
            as Map,
      );
      if (mounted) Navigator.pop(context, value);
    } catch (e) {
      if (mounted) notice(context, message(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Новая заявка')),
    body: Form(
      key: form,
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Text(
            'Что нужно исправить?',
            style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          const Text('Выберите отдел, укажите кабинет и опишите проблему.'),
          const SizedBox(height: 24),
          DropdownButtonFormField<String>(
            initialValue: department,
            decoration: const InputDecoration(
              labelText: 'Кому направить заявку',
            ),
            items: const [
              DropdownMenuItem(value: 'it', child: Text('IT-отдел')),
              DropdownMenuItem(value: 'tech', child: Text('Техперсонал')),
            ],
            onChanged: busy
                ? null
                : (value) => setState(() => department = value!),
          ),
          const SizedBox(height: 16),
          if (department == 'it') ...[
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: const Color(0xFFFFF3B0),
                border: Border.all(color: const Color(0xFFD5A000)),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Text(
                'Если ваша заявка связана с СУШ, «Единым профилем», ЕИОС или другими платформами, пожалуйста, укажите свои ФИО, ИИН и должность.',
                style: TextStyle(
                  color: Color(0xFF4D3900),
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            const SizedBox(height: 16),
          ],
          TextFormField(
            controller: room,
            maxLength: 80,
            enabled: !busy,
            decoration: const InputDecoration(
              labelText: 'Кабинет',
              hintText: 'Например, 204 или библиотека',
            ),
            validator: (v) =>
                (v ?? '').trim().isEmpty ? 'Укажите кабинет' : null,
          ),
          const SizedBox(height: 16),
          TextFormField(
            controller: description,
            minLines: 5,
            maxLines: 10,
            maxLength: 3000,
            enabled: !busy,
            decoration: const InputDecoration(
              labelText: 'Описание проблемы',
              alignLabelWithHint: true,
              hintText:
                  'Например, проектор не показывает изображение с ноутбука',
            ),
            validator: (v) => (v ?? '').trim().length < 5
                ? 'Опишите проблему подробнее'
                : null,
          ),
          const SizedBox(height: 24),
          PhotoChooser(
            enabled: !busy,
            onChanged: (value) => selectedPhotos = value,
          ),
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: busy ? null : submit,
            icon: const Icon(Icons.send_outlined),
            label: Text(busy ? 'Отправляем…' : 'Отправить заявку'),
          ),
        ],
      ),
    ),
  );
}

class TicketScreen extends StatefulWidget {
  final Api api;
  final Json user;
  final int id;
  const TicketScreen({
    super.key,
    required this.api,
    required this.user,
    required this.id,
  });
  @override
  State<TicketScreen> createState() => _TicketScreenState();
}

class _TicketScreenState extends State<TicketScreen> {
  Json? ticket;
  String? error;
  bool busy = false;
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final value = Map<String, dynamic>.from(
        await widget.api.call('GET', '/tickets/${widget.id}') as Map,
      );
      if (mounted)
        setState(() {
          ticket = value;
          error = null;
        });
    } catch (e) {
      if (mounted) setState(() => error = message(e));
    }
  }

  Future<void> claim() async {
    if (busy) return;
    setState(() => busy = true);
    try {
      await widget.api.call('POST', '/tickets/${widget.id}/claim');
      if (mounted) notice(context, 'Заявка закреплена за вами');
    } catch (e) {
      if (mounted) notice(context, message(e));
    } finally {
      await load();
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> close() async {
    if (busy) return;
    final closed = await Navigator.push<bool>(
      context,
      MaterialPageRoute<bool>(
        builder: (_) => CloseScreen(
          api: widget.api,
          id: widget.id,
          number: ticket!['number'],
        ),
      ),
    );
    if (mounted && closed == true) {
      notice(context, 'Заявка закрыта и учтена в вашей статистике');
      await load();
    }
  }

  Future<void> changeTicket(String action) async {
    final changed = await Navigator.push<bool>(
      context,
      MaterialPageRoute<bool>(
        builder: (_) => ChangeTicketScreen(
          api: widget.api,
          ticket: ticket!,
          user: widget.user,
          action: action,
        ),
      ),
    );
    if (mounted && changed == true) await load();
  }

  Future<void> addPhotos() async {
    final added = await Navigator.push<bool>(
      context,
      MaterialPageRoute<bool>(
        builder: (_) => PhotoUploadScreen(
          api: widget.api,
          ticketId: widget.id,
          remaining: 5 - (ticket!['photos'] as List).length,
        ),
      ),
    );
    if (mounted && added == true) await load();
  }

  @override
  Widget build(BuildContext context) {
    final t = ticket;
    final manages =
        ['it', 'tech'].contains(widget.user['role']) &&
        widget.user['role'] == t?['department'];
    final canClaim = manages && t?['status'] == 'new';
    final canClose =
        manages &&
        t?['status'] == 'in_progress' &&
        t?['assignee_id'] == widget.user['id'];
    final canReopen =
        t?['status'] == 'closed' &&
        (manages || t?['requester_id'] == widget.user['id']);
    return Scaffold(
      appBar: AppBar(
        title: Text(t?['number'] ?? 'Заявка'),
        actions: [IconButton(onPressed: load, icon: const Icon(Icons.refresh))],
      ),
      body: t == null && error == null
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: load,
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.all(20),
                children: [
                  if (error != null)
                    Text(error!, style: const TextStyle(color: Colors.red)),
                  if (t != null) ...[
                    Text(
                      departmentName(t['department']),
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 12),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: StatusPill(t['status']),
                    ),
                    const SizedBox(height: 18),
                    Text(
                      'Кабинет ${t['room']}',
                      style: Theme.of(context).textTheme.headlineSmall,
                    ),
                    const SizedBox(height: 12),
                    SelectableText(
                      t['description'],
                      style: const TextStyle(fontSize: 17),
                    ),
                    const Divider(height: 36),
                    Text('Заявитель: ${t['requester_name']}'),
                    const SizedBox(height: 8),
                    Text(
                      'Исполнитель: ${t['assignee_name'] ?? 'Ещё не назначен'}',
                    ),
                    const SizedBox(height: 8),
                    Text('Создана: ${dateLabel(t['created_at'])}'),
                    if (t['closed_at'] != null)
                      Text('Закрыта: ${dateLabel(t['closed_at'])}'),
                    const Text(
                      'Время Астаны (UTC+5)',
                      style: TextStyle(fontSize: 12, color: Colors.black54),
                    ),
                    if (t['status'] == 'closed') ...[
                      const Divider(height: 36),
                      const Text(
                        'Что сделано',
                        style: TextStyle(fontWeight: FontWeight.bold),
                      ),
                      const SizedBox(height: 8),
                      SelectableText(t['resolution']),
                    ],
                    const SizedBox(height: 24),
                    if (canClaim)
                      FilledButton.icon(
                        onPressed: busy ? null : claim,
                        icon: const Icon(Icons.pan_tool_alt_outlined),
                        label: Text(busy ? 'Сохраняем…' : 'Взять в работу'),
                      ),
                    if (canClose)
                      FilledButton.icon(
                        onPressed: busy ? null : close,
                        icon: const Icon(Icons.check_circle_outline),
                        label: const Text('Выполнить и закрыть'),
                      ),
                    if (canClose)
                      OutlinedButton.icon(
                        onPressed: busy ? null : () => changeTicket('transfer'),
                        icon: const Icon(Icons.swap_horiz),
                        label: const Text('Передать другому исполнителю'),
                      ),
                    if (canReopen)
                      OutlinedButton.icon(
                        onPressed: busy ? null : () => changeTicket('reopen'),
                        icon: const Icon(Icons.replay),
                        label: const Text('Открыть повторно'),
                      ),
                    const Divider(height: 36),
                    Text(
                      'Фотографии (${(t['photos'] as List).length}/5)',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    ...(t['photos'] as List).asMap().entries.map(
                      (entry) => ListTile(
                        leading: const Icon(Icons.image_outlined),
                        title: Text('Фотография ${entry.key + 1}'),
                        trailing: const Icon(Icons.zoom_in),
                        onTap: () => Navigator.push(
                          context,
                          MaterialPageRoute<void>(
                            builder: (_) => PhotoScreen(
                              api: widget.api,
                              ticketId: widget.id,
                              photoId: entry.value['id'],
                            ),
                          ),
                        ),
                      ),
                    ),
                    if (t['status'] != 'closed' &&
                        (t['photos'] as List).length < 5)
                      OutlinedButton.icon(
                        onPressed: busy ? null : addPhotos,
                        icon: const Icon(Icons.add_photo_alternate_outlined),
                        label: const Text('Добавить фотографии'),
                      ),
                    const Divider(height: 36),
                    Text(
                      'История заявки',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    ...(t['history'] as List).map((raw) {
                      final e = raw as Map;
                      final action = switch (e['action']) {
                        'created' => 'Создал заявку',
                        'claimed' => 'Взял в работу',
                        'closed' => 'Закрыл заявку',
                        'reopened' => 'Открыл повторно',
                        'transferred' => 'Передал заявку',
                        'photos_added' => 'Прикрепил фото',
                        _ => e['action'].toString(),
                      };
                      return ListTile(
                        contentPadding: EdgeInsets.zero,
                        leading: const Icon(Icons.history),
                        title: Text('$action • ${e['actor_name']}'),
                        subtitle: Text(
                          '${dateLabel(e['created_at'])}${(e['note'] ?? '').toString().isEmpty ? '' : '\n${e['note']}'}',
                        ),
                      );
                    }),
                  ],
                ],
              ),
            ),
    );
  }
}

class CloseScreen extends StatefulWidget {
  final Api api;
  final int id;
  final String number;
  const CloseScreen({
    super.key,
    required this.api,
    required this.id,
    required this.number,
  });
  @override
  State<CloseScreen> createState() => _CloseScreenState();
}

class _CloseScreenState extends State<CloseScreen> {
  final form = GlobalKey<FormState>();
  final resolution = TextEditingController();
  bool busy = false;
  @override
  void dispose() {
    resolution.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (busy || !form.currentState!.validate()) return;
    setState(() => busy = true);
    try {
      await widget.api.call('POST', '/tickets/${widget.id}/close', {
        'resolution': resolution.text.trim(),
      });
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) notice(context, message(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text('Закрыть ${widget.number}')),
    body: Form(
      key: form,
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Text(
            'Что было сделано?',
            style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 12),
          const Text('Результат сохранится в истории и будет виден учителю.'),
          const SizedBox(height: 20),
          TextFormField(
            controller: resolution,
            enabled: !busy,
            minLines: 4,
            maxLines: 10,
            maxLength: 3000,
            decoration: const InputDecoration(
              labelText: 'Результат работы',
              alignLabelWithHint: true,
              hintText:
                  'Например, заменил HDMI-кабель, изображение восстановлено',
            ),
            validator: (v) =>
                (v ?? '').trim().length < 3 ? 'Укажите результат работы' : null,
          ),
          const SizedBox(height: 24),
          FilledButton(
            onPressed: busy ? null : submit,
            child: Text(busy ? 'Сохраняем…' : 'Закрыть заявку'),
          ),
        ],
      ),
    ),
  );
}

class PhotoChooser extends StatefulWidget {
  final bool enabled;
  final int limit;
  final ValueChanged<List<Uint8List>> onChanged;
  const PhotoChooser({
    super.key,
    required this.enabled,
    required this.onChanged,
    this.limit = 5,
  });
  @override
  State<PhotoChooser> createState() => _PhotoChooserState();
}

class _PhotoChooserState extends State<PhotoChooser> {
  final images = <Uint8List>[];
  bool picking = false;
  Future<void> choose({bool camera = false}) async {
    if (picking || !widget.enabled) return;
    setState(() => picking = true);
    try {
      final picker = ImagePicker();
      List<XFile> files;
      if (camera) {
        final file = await picker.pickImage(
          source: ImageSource.camera,
          maxWidth: 1600,
          maxHeight: 1600,
          imageQuality: 80,
          requestFullMetadata: false,
        );
        files = file == null ? [] : [file];
      } else {
        files = await picker.pickMultiImage(
          maxWidth: 1600,
          maxHeight: 1600,
          imageQuality: 80,
          requestFullMetadata: false,
        );
      }
      final added = <Uint8List>[];
      for (final file in files) {
        if (images.length + added.length >= widget.limit) {
          if (mounted)
            notice(
              context,
              'Можно добавить ещё ${widget.limit - images.length} фото',
            );
          break;
        }
        if (await file.length() > 4 * 1024 * 1024) {
          if (mounted)
            notice(
              context,
              'Фото больше 4 МБ. Уменьшите его и выберите снова.',
            );
          continue;
        }
        added.add(await file.readAsBytes());
      }
      if (!mounted) return;
      setState(() => images.addAll(added));
      widget.onChanged(List.of(images));
    } catch (e) {
      if (mounted) notice(context, 'Не удалось выбрать фото: ${message(e)}');
    } finally {
      if (mounted) setState(() => picking = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Text('Фотографии', style: TextStyle(fontWeight: FontWeight.bold)),
      const Text('JPEG, PNG или WebP • до 4 МБ каждое • максимум 5 в заявке'),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: images
            .asMap()
            .entries
            .map(
              (e) => SizedBox(
                width: 112,
                height: 112,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    Image.memory(
                      e.value,
                      fit: BoxFit.cover,
                      errorBuilder: (_, error, stack) =>
                          const Icon(Icons.broken_image),
                    ),
                    Positioned(
                      right: 0,
                      top: 0,
                      child: IconButton.filled(
                        tooltip: 'Убрать фото',
                        onPressed: !widget.enabled || picking
                            ? null
                            : () {
                                setState(() => images.removeAt(e.key));
                                widget.onChanged(List.of(images));
                              },
                        icon: const Icon(Icons.close),
                      ),
                    ),
                  ],
                ),
              ),
            )
            .toList(),
      ),
      if (images.length < widget.limit)
        Wrap(
          spacing: 8,
          children: [
            OutlinedButton.icon(
              onPressed: widget.enabled && !picking ? () => choose() : null,
              icon: const Icon(Icons.photo_library_outlined),
              label: Text(picking ? 'Загружаем…' : 'Выбрать фото'),
            ),
            if (!kIsWeb)
              OutlinedButton.icon(
                onPressed: widget.enabled && !picking
                    ? () => choose(camera: true)
                    : null,
                icon: const Icon(Icons.camera_alt_outlined),
                label: const Text('Снять фото'),
              ),
          ],
        ),
    ],
  );
}

class PhotoScreen extends StatefulWidget {
  final Api api;
  final int ticketId, photoId;
  const PhotoScreen({
    super.key,
    required this.api,
    required this.ticketId,
    required this.photoId,
  });
  @override
  State<PhotoScreen> createState() => _PhotoScreenState();
}

class _PhotoScreenState extends State<PhotoScreen> {
  late Future<Uint8List> image;
  Future<Uint8List> fetch() async {
    final data =
        await widget.api.call(
              'GET',
              '/tickets/${widget.ticketId}/photos/${widget.photoId}',
            )
            as Map;
    return base64Decode(data['data'] as String);
  }

  @override
  void initState() {
    super.initState();
    image = fetch();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Фотография'),
      actions: [
        IconButton(
          onPressed: () => setState(() => image = fetch()),
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: FutureBuilder<Uint8List>(
      future: image,
      builder: (context, snapshot) {
        if (snapshot.hasError)
          return Center(child: Text(message(snapshot.error!)));
        if (!snapshot.hasData)
          return const Center(child: CircularProgressIndicator());
        return Center(
          child: InteractiveViewer(
            maxScale: 6,
            child: Image.memory(snapshot.data!, fit: BoxFit.contain),
          ),
        );
      },
    ),
  );
}

class PhotoUploadScreen extends StatefulWidget {
  final Api api;
  final int ticketId, remaining;
  const PhotoUploadScreen({
    super.key,
    required this.api,
    required this.ticketId,
    required this.remaining,
  });
  @override
  State<PhotoUploadScreen> createState() => _PhotoUploadScreenState();
}

class _PhotoUploadScreenState extends State<PhotoUploadScreen> {
  List<Uint8List> images = [];
  bool busy = false;
  Future<void> save() async {
    if (busy || images.isEmpty) return;
    setState(() => busy = true);
    try {
      await widget.api.call('POST', '/tickets/${widget.ticketId}/photos', {
        'photos': images.map((p) => {'data': base64Encode(p)}).toList(),
      });
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) notice(context, message(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Добавить фотографии')),
    body: ListView(
      padding: const EdgeInsets.all(20),
      children: [
        PhotoChooser(
          enabled: !busy,
          limit: widget.remaining,
          onChanged: (v) => setState(() => images = v),
        ),
        const SizedBox(height: 20),
        FilledButton(
          onPressed: busy || images.isEmpty ? null : save,
          child: Text(busy ? 'Отправляем…' : 'Прикрепить'),
        ),
      ],
    ),
  );
}

class ChangeTicketScreen extends StatefulWidget {
  final Api api;
  final Json ticket, user;
  final String action;
  const ChangeTicketScreen({
    super.key,
    required this.api,
    required this.ticket,
    required this.user,
    required this.action,
  });
  @override
  State<ChangeTicketScreen> createState() => _ChangeTicketScreenState();
}

class _ChangeTicketScreenState extends State<ChangeTicketScreen> {
  final form = GlobalKey<FormState>();
  final reason = TextEditingController();
  List<Json>? staff;
  String? assigneeId, error;
  bool busy = false;
  bool get transfer => widget.action == 'transfer';
  @override
  void initState() {
    super.initState();
    if (transfer) loadStaff();
  }

  @override
  void dispose() {
    reason.dispose();
    super.dispose();
  }

  Future<void> loadStaff() async {
    try {
      final result = await widget.api.list('/staff');
      if (mounted)
        setState(() {
          staff = result.where((u) => u['id'] != widget.user['id']).toList();
          error = null;
        });
    } catch (e) {
      if (mounted) setState(() => error = message(e));
    }
  }

  Future<void> save() async {
    if (busy || !form.currentState!.validate()) return;
    setState(() => busy = true);
    try {
      await widget.api.call(
        'POST',
        '/tickets/${widget.ticket['id']}/${widget.action}',
        {'reason': reason.text.trim(), if (transfer) 'assignee_id': assigneeId},
      );
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) notice(context, message(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(transfer ? 'Передать заявку' : 'Открыть повторно'),
    ),
    body: Form(
      key: form,
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Text(
            widget.ticket['number'],
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 16),
          Text(
            transfer
                ? 'Выберите коллегу своего отдела. Он станет исполнителем заявки.'
                : 'Заявка вернётся в очередь своего отдела. Номер, фотографии и история сохранятся.',
          ),
          const SizedBox(height: 20),
          if (transfer) ...[
            if (error != null) ...[
              Text(error!),
              TextButton(onPressed: loadStaff, child: const Text('Повторить')),
            ] else if (staff == null)
              const LinearProgressIndicator()
            else if (staff!.isEmpty)
              const Text(
                'Нет других исполнителей. Коллеге нужно войти в NEAM с ролью вашего отдела.',
              )
            else
              DropdownButtonFormField<String>(
                initialValue: assigneeId,
                isExpanded: true,
                decoration: const InputDecoration(
                  labelText: 'Новый исполнитель',
                ),
                items: staff!
                    .map(
                      (u) => DropdownMenuItem<String>(
                        value: u['id'],
                        child: Text(u['name']),
                      ),
                    )
                    .toList(),
                onChanged: busy ? null : (v) => setState(() => assigneeId = v),
                validator: (v) => v == null ? 'Выберите исполнителя' : null,
              ),
            const SizedBox(height: 20),
          ],
          TextFormField(
            controller: reason,
            enabled: !busy,
            minLines: 3,
            maxLines: 8,
            maxLength: 3000,
            decoration: InputDecoration(
              labelText: transfer ? 'Причина передачи' : 'Что нужно доделать',
              alignLabelWithHint: true,
            ),
            validator: (v) =>
                (v ?? '').trim().length < 3 ? 'Укажите причину' : null,
          ),
          const SizedBox(height: 20),
          FilledButton(
            onPressed: busy || (transfer && assigneeId == null) ? null : save,
            child: Text(
              busy
                  ? 'Сохраняем…'
                  : transfer
                  ? 'Передать заявку'
                  : 'Открыть повторно',
            ),
          ),
        ],
      ),
    ),
  );
}
