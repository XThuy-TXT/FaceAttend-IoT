import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../logic.dart';

const _muted = Color(0xFF6B736E);
const _warn = Color(0xFFB86E00);

/// Tab Trợ lý AI: hỏi bằng tiếng Việt, trợ lý chạy trên máy chủ công ty trả lời (không cần Internet).
/// Đơn xin nghỉ trợ lý soạn chỉ là nháp; bấm "Gửi đơn" mới gọi API gửi đơn như tab Nghỉ phép.
class AssistantTab extends StatefulWidget {
  final ApiClient api;
  const AssistantTab({super.key, required this.api});

  @override
  State<AssistantTab> createState() => _AssistantTabState();
}

class _AssistantTabState extends State<AssistantTab> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final List<ChatMessage> _msgs = [];
  final List<Map<String, dynamic>> _sent = [];
  List<String> _chips = const [];
  Map<String, dynamic>? _state;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _say('Xin chào', echo: false);
  }

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _toEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(_scroll.position.maxScrollExtent,
            duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
      }
    });
  }

  Future<void> _say(String text, {bool echo = true}) async {
    final t = text.trim();
    if (t.isEmpty || _busy) return;
    setState(() {
      if (echo) _msgs.add(ChatMessage(true, t));
      _busy = true;
      _chips = const [];
    });
    _input.clear();
    _toEnd();
    try {
      final res = await widget.api.assistantChat(t, _state);
      if (!mounted) return;
      setState(() {
        final st = res['state'];
        _state = st == null ? null : Map<String, dynamic>.from(st as Map);
        _msgs.add(botMessage(res));
        _chips = suggestionsOf(res);
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _msgs.add(ChatMessage(false, 'Lỗi: ${e.message}')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    _toEnd();
  }

  bool _isSent(Map<String, dynamic> card) => _sent.any((c) => identical(c, card));

  Future<void> _submit(Map<String, dynamic> card) async {
    final (type, from, to, reason) = leaveArgsFromCard(card);
    setState(() => _sent.add(card));
    try {
      await widget.api.createLeave(type, from, to, reason);
      if (!mounted) return;
      setState(() {
        _state = null;
        _msgs.add(ChatMessage(false,
            'Đã gửi đơn ${leaveTypeLabel(type).toLowerCase()} ${card['days']} ngày, chờ trưởng phòng duyệt. '
            'Xem trạng thái ở tab Nghỉ phép.'));
      });
      _toEnd();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _sent.removeWhere((c) => identical(c, card)));
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Không gửi được: ${e.message}')));
    }
  }

  void _copy(String text) {
    Clipboard.setData(ClipboardData(text: text));
    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Đã sao chép đơn')));
  }

  Widget _card(Map<String, dynamic> c) {
    final type = c['type'];
    if (type == 'table') {
      final cols = (c['columns'] as List).map((e) => e.toString()).toList();
      final rows = (c['rows'] as List).map((r) => (r as List).map((v) => v.toString()).toList()).toList();
      return _Panel(
        title: c['title'].toString(),
        child: SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: DataTable(
            headingRowHeight: 32,
            dataRowMinHeight: 28,
            dataRowMaxHeight: 40,
            columnSpacing: 14,
            horizontalMargin: 4,
            columns: [
              for (final h in cols) DataColumn(label: Text(h, style: const TextStyle(fontWeight: FontWeight.bold))),
            ],
            rows: [
              for (final r in rows) DataRow(cells: [for (final v in r) DataCell(Text(v))]),
            ],
          ),
        ),
      );
    }
    if (type == 'leave_draft') {
      final warnings = ((c['warnings'] as List?) ?? const []).map((e) => e.toString()).toList();
      final sent = _isSent(c);
      final can = c['can_submit'] == true && !sent;
      final letter = c['letter'].toString();
      return _Panel(
        title: 'Nháp đơn: ${c['leave_type_label']} · ${c['days']} ngày',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          for (final w in warnings)
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Text('• $w', style: const TextStyle(color: _warn, fontSize: 13)),
            ),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            margin: const EdgeInsets.symmetric(vertical: 6),
            decoration: BoxDecoration(
              color: const Color(0xFFFFFDF6),
              border: Border.all(color: const Color(0xFFE2E5DF)),
              borderRadius: BorderRadius.circular(8),
            ),
            child: SelectableText(letter, style: const TextStyle(fontFamily: 'serif', fontSize: 13.5)),
          ),
          Wrap(spacing: 8, children: [
            FilledButton(onPressed: can ? () => _submit(c) : null, child: Text(sent ? 'Đã gửi' : 'Gửi đơn')),
            OutlinedButton(onPressed: () => _copy(letter), child: const Text('Sao chép')),
          ]),
        ]),
      );
    }
    return _Panel(
      title: 'Nội quy · ${c['title']}',
      child: Text(c['text'].toString(), style: const TextStyle(fontSize: 13)),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Expanded(
        child: ListView.builder(
          controller: _scroll,
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 8),
          itemCount: _msgs.length + (_busy ? 1 : 0),
          itemBuilder: (context, i) {
            if (i >= _msgs.length) {
              return const _Bubble(fromMe: false, child: Text('Đang suy nghĩ…', style: TextStyle(color: _muted)));
            }
            final m = _msgs[i];
            return _Bubble(
              fromMe: m.fromMe,
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                SelectableText(m.text, style: TextStyle(color: m.fromMe ? Colors.white : null, height: 1.35)),
                for (final c in m.cards) _card(c),
              ]),
            );
          },
        ),
      ),
      if (_chips.isNotEmpty)
        SizedBox(
          height: 46,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            children: [
              for (final s in _chips)
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ActionChip(label: Text(s), onPressed: () => _say(s)),
                ),
            ],
          ),
        ),
      SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 6, 8, 10),
          child: Row(children: [
            Expanded(
              child: TextField(
                controller: _input,
                maxLength: 500,
                textInputAction: TextInputAction.send,
                onSubmitted: (v) => _say(v),
                decoration: const InputDecoration(
                  hintText: 'Ví dụ: viết đơn xin nghỉ ốm ngày mai',
                  counterText: '',
                  border: OutlineInputBorder(),
                  isDense: true,
                ),
              ),
            ),
            const SizedBox(width: 6),
            IconButton.filled(
              onPressed: _busy ? null : () => _say(_input.text),
              icon: const Icon(Icons.send),
              tooltip: 'Gửi',
            ),
          ]),
        ),
      ),
    ]);
  }
}

class _Bubble extends StatelessWidget {
  final bool fromMe;
  final Widget child;
  const _Bubble({required this.fromMe, required this.child});

  @override
  Widget build(BuildContext context) {
    final brand = Theme.of(context).colorScheme.primary;
    return Align(
      alignment: fromMe ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * 0.88),
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
        decoration: BoxDecoration(
          color: fromMe ? brand : const Color(0xFFF1F3EE),
          borderRadius: BorderRadius.circular(12),
        ),
        child: child,
      ),
    );
  }
}

class _Panel extends StatelessWidget {
  final String title;
  final Widget child;
  const _Panel({required this.title, required this.child});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xFFE2E5DF)),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(title, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13)),
        const SizedBox(height: 6),
        child,
      ]),
    );
  }
}
