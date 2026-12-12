import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../api.dart';
import '../logic.dart';
import 'checkin_screen.dart';
import 'setup_screen.dart';

Color toneColor(String tone) => switch (tone) {
      'ok' => const Color(0xFF0F6E56),
      'warn' => const Color(0xFFB86E00),
      'err' => const Color(0xFFB3261E),
      'info' => const Color(0xFF2D5B9A),
      _ => const Color(0xFF6B736E),
    };

class HomeScreen extends StatefulWidget {
  final ApiClient api;
  final Map<String, dynamic> employee;
  const HomeScreen({super.key, required this.api, required this.employee});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  List<Map<String, dynamic>> _records = [];
  Map<String, dynamic>? _month;
  String? _error;
  bool _loading = true;

  int get _id => widget.employee['id'] as int;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final now = DateTime.now();
      final from = isoDate(now.subtract(const Duration(days: 14)));
      final recs = await widget.api.attendance(_id, from);
      final month = await widget.api.monthlyFor(_id, isoDate(now).substring(0, 7));
      setState(() {
        _records = recs;
        _month = month;
        _error = null;
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _logout() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('code');
    if (!mounted) return;
    Navigator.of(context).pushReplacement(MaterialPageRoute(
        builder: (_) => SetupScreen(initialServer: widget.api.base)));
  }

  Future<void> _checkIn() async {
    await Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => CheckInScreen(api: widget.api, employeeId: _id)));
    _load();
  }

  Widget _stat(String label, Object? value) => Expanded(
        child: Column(children: [
          Text('${value ?? 0}', style: const TextStyle(fontSize: 26, fontWeight: FontWeight.bold)),
          Text(label, style: const TextStyle(color: Color(0xFF6B736E))),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final today = todayView(_records, isoDate(DateTime.now()));
    final days = groupByDay(_records);
    final e = widget.employee;
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Theme.of(context).colorScheme.primary,
        foregroundColor: Colors.white,
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Xin chào, ${e['name']}', style: const TextStyle(fontSize: 18)),
          Text('${e['code']} · ${e['department'] ?? ''}', style: const TextStyle(fontSize: 13)),
        ]),
        actions: [IconButton(onPressed: _logout, icon: const Icon(Icons.logout), tooltip: 'Đổi nhân viên')],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _checkIn,
        icon: const Icon(Icons.camera_front),
        label: const Text('Chấm công'),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(14, 14, 14, 90),
          children: [
            if (_error != null)
              Card(
                color: const Color(0xFFFDECEA),
                child: Padding(padding: const EdgeInsets.all(14), child: Text(_error!)),
              ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(children: [
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      const Text('Hôm nay', style: TextStyle(color: Color(0xFF6B736E))),
                      Text(today.big, style: const TextStyle(fontSize: 34, fontWeight: FontWeight.bold)),
                      Text(today.detail, style: const TextStyle(color: Color(0xFF6B736E))),
                    ]),
                  ),
                  if (today.badge.isNotEmpty)
                    Chip(
                      label: Text(today.badge, style: TextStyle(color: toneColor(today.tone))),
                      side: BorderSide(color: toneColor(today.tone)),
                    ),
                ]),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 16),
                child: Row(children: [
                  _stat('Ngày công', _month?['days_present']),
                  _stat('Lần muộn', _month?['late_count']),
                  _stat('Về sớm', _month?['early_leave_count']),
                ]),
              ),
            ),
            const Padding(
              padding: EdgeInsets.fromLTRB(4, 12, 4, 6),
              child: Text('Lịch sử 14 ngày', style: TextStyle(fontWeight: FontWeight.bold)),
            ),
            if (_loading) const LinearProgressIndicator(),
            if (!_loading && days.isEmpty) const Padding(padding: EdgeInsets.all(8), child: Text('Chưa có dữ liệu')),
            for (final d in days)
              Card(
                child: ListTile(
                  title: Text(formatDateVi(d.day)),
                  subtitle: Text(
                      '${formatTime(d.inTs).isEmpty ? '–' : formatTime(d.inTs)} → ${formatTime(d.outTs).isEmpty ? '–' : formatTime(d.outTs)} · ${workHours(d.inTs, d.outTs)} giờ'),
                  trailing: Text(
                    statusLabel(d.status) + (d.minutesLate > 0 ? ' ${d.minutesLate}′' : ''),
                    style: TextStyle(color: toneColor(statusTone(d.status)), fontWeight: FontWeight.w600),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
