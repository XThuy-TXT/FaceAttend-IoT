/// Logic thuần (không giao diện) của app nhân viên -> unit test bằng `flutter test`.
/// Port từ web/js/utils.js và mobile/js/mobile.js để App native và PWA hiển thị giống nhau.
library;

const statusVi = {
  'ON_TIME': 'Đúng giờ',
  'LATE': 'Đi muộn',
  'EARLY_LEAVE': 'Về sớm',
  'NORMAL_OUT': 'Ra ca',
};

String statusLabel(String? s) => statusVi[s] ?? (s ?? '');

String kindLabel(String? k) => k == 'IN' ? 'Vào' : (k == 'OUT' ? 'Ra' : (k ?? ''));

/// Tông màu: ok | warn | muted
String statusTone(String? s) {
  if (s == 'ON_TIME' || s == 'NORMAL_OUT') return 'ok';
  if (s == 'LATE' || s == 'EARLY_LEAVE') return 'warn';
  return 'muted';
}

String two(int n) => n.toString().padLeft(2, '0');

String isoDate(DateTime d) => '${d.year}-${two(d.month)}-${two(d.day)}';

/// "2026-12-14T08:05:33" -> "08:05"
String formatTime(String? iso) {
  if (iso == null || !iso.contains('T')) return '';
  final t = iso.split('T')[1];
  return t.length >= 5 ? t.substring(0, 5) : t;
}

/// "2026-12-14" -> "14/12/2026"
String formatDateVi(String? iso) {
  if (iso == null || iso.length < 10) return '';
  final p = iso.substring(0, 10).split('-');
  return '${p[2]}/${p[1]}/${p[0]}';
}

String normalizeCode(String? s) => (s ?? '').trim().toUpperCase();

/// Chuẩn hoá địa chỉ server người dùng gõ: thêm http://, bỏ "/" cuối, mặc định cổng 8000.
String? normalizeServer(String? input) {
  var s = (input ?? '').trim();
  if (s.isEmpty) return null;
  if (!s.startsWith('http://') && !s.startsWith('https://')) s = 'http://$s';
  while (s.endsWith('/')) {
    s = s.substring(0, s.length - 1);
  }
  final uri = Uri.tryParse(s);
  if (uri == null || uri.host.isEmpty) return null;
  // http không ghi cổng -> cổng mặc định của server FaceAttend là 8000; https giữ cổng 443
  if (!uri.hasPort && uri.scheme == 'http') s = 'http://${uri.host}:8000${uri.path}';
  return s;
}

class TodayView {
  final String big;
  final String detail;
  final String badge;
  final String tone;
  const TodayView(this.big, this.detail, this.badge, this.tone);
}

TodayView todayView(List<Map<String, dynamic>> records, String today) {
  final mine = records.where((r) => r['day'] == today).toList();
  final ins = mine.where((r) => r['kind'] == 'IN').toList()
    ..sort((a, b) => (a['ts'] as String).compareTo(b['ts'] as String));
  final outs = mine.where((r) => r['kind'] == 'OUT').toList()
    ..sort((a, b) => (b['ts'] as String).compareTo(a['ts'] as String));
  if (ins.isEmpty) return const TodayView('–', 'Chưa chấm công', '', 'muted');
  final first = ins.first;
  final off = (first['minutes_off'] ?? 0) as int;
  return TodayView(
    formatTime(first['ts'] as String?),
    outs.isNotEmpty ? 'Ra lúc ${formatTime(outs.first['ts'] as String?)}' : 'Đã vào ca',
    statusLabel(first['status'] as String?) + (off > 0 ? ' $off phút' : ''),
    statusTone(first['status'] as String?),
  );
}

class DayRow {
  final String day;
  String? inTs;
  String? outTs;
  String? status;
  int minutesLate = 0;
  DayRow(this.day);
}

/// Gộp lượt VÀO/RA thành 1 dòng / ngày (ngày mới nhất trước).
List<DayRow> groupByDay(List<Map<String, dynamic>> records) {
  final map = <String, DayRow>{};
  for (final r in records) {
    final day = r['day'] as String;
    final g = map.putIfAbsent(day, () => DayRow(day));
    final ts = r['ts'] as String;
    if (r['kind'] == 'IN') {
      if (g.inTs == null || ts.compareTo(g.inTs!) < 0) {
        g.inTs = ts;
        g.status = r['status'] as String?;
        g.minutesLate = r['status'] == 'LATE' ? (r['minutes_off'] ?? 0) as int : 0;
      }
    } else if (g.outTs == null || ts.compareTo(g.outTs!) > 0) {
      g.outTs = ts;
    }
  }
  final rows = map.values.toList()..sort((a, b) => b.day.compareTo(a.day));
  return rows;
}

double workHours(String? inIso, String? outIso) {
  if (inIso == null || outIso == null) return 0;
  final a = DateTime.tryParse(inIso), b = DateTime.tryParse(outIso);
  if (a == null || b == null) return 0;
  final h = b.difference(a).inMinutes / 60.0;
  return h <= 0 ? 0 : (h * 10).round() / 10;
}

class RecognitionMessage {
  final String text;
  final String tone; // ok | warn | err | info
  final bool done; // dừng camera
  const RecognitionMessage(this.text, this.tone, this.done);
}

/// Diễn giải kết quả /api/recognize; [myId] = nhân viên đang đăng nhập (chống chấm hộ).
RecognitionMessage recognitionMessage(Map<String, dynamic>? res, int myId) {
  if (res == null) return const RecognitionMessage('Lỗi kết nối server', 'err', false);
  if (res['reason'] == 'no_face') {
    return const RecognitionMessage('Không thấy khuôn mặt, hãy nhìn thẳng camera', 'warn', false);
  }
  if (res['recognized'] != true) {
    final s = ((res['score'] ?? 0) as num).toStringAsFixed(2);
    return RecognitionMessage('Không nhận ra (điểm $s)', 'err', false);
  }
  final emp = res['employee'] as Map<String, dynamic>;
  if (emp['id'] != myId) {
    return RecognitionMessage('Khuôn mặt là ${emp['name']}, không phải bạn', 'warn', false);
  }
  final a = (res['attendance'] ?? {}) as Map<String, dynamic>;
  if (a['duplicate'] == true) {
    return RecognitionMessage('Bạn đã chấm công lúc ${formatTime(a['ts'] as String?)}', 'info', true);
  }
  final st = a['status'] as String?;
  return RecognitionMessage(
    '${kindLabel(a['kind'] as String?)} ${formatTime(a['ts'] as String?)} · ${statusLabel(st)}',
    statusTone(st) == 'warn' ? 'warn' : 'ok',
    true,
  );
}
