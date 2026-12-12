import 'package:faceattend_app/logic.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('định dạng', () {
    test('nhãn trạng thái + tông màu', () {
      expect(statusLabel('LATE'), 'Đi muộn');
      expect(statusLabel('XYZ'), 'XYZ');
      expect(statusTone('ON_TIME'), 'ok');
      expect(statusTone('EARLY_LEAVE'), 'warn');
      expect(kindLabel('IN'), 'Vào');
    });
    test('ngày giờ', () {
      expect(formatTime('2026-12-14T08:05:33'), '08:05');
      expect(formatTime(null), '');
      expect(formatDateVi('2026-12-14'), '14/12/2026');
      expect(isoDate(DateTime(2026, 1, 5)), '2026-01-05');
    });
    test('normalizeCode', () {
      expect(normalizeCode('  nv001 '), 'NV001');
      expect(normalizeCode(null), '');
    });
  });

  group('normalizeServer', () {
    test('thêm http và cổng 8000', () {
      expect(normalizeServer('192.168.1.10'), 'http://192.168.1.10:8000');
      expect(normalizeServer('http://192.168.1.10:9000/'), 'http://192.168.1.10:9000');
      expect(normalizeServer('https://abc.trycloudflare.com'), 'https://abc.trycloudflare.com');
    });
    test('rỗng thì null', () {
      expect(normalizeServer('  '), isNull);
    });
  });

  group('todayView', () {
    test('chưa chấm công', () {
      expect(todayView([], '2026-12-14').detail, 'Chưa chấm công');
    });
    test('giờ vào sớm nhất, giờ ra muộn nhất', () {
      final recs = [
        {'day': '2026-12-14', 'kind': 'IN', 'ts': '2026-12-14T08:15:00', 'status': 'LATE', 'minutes_off': 15},
        {'day': '2026-12-14', 'kind': 'OUT', 'ts': '2026-12-14T12:00:00', 'status': 'EARLY_LEAVE', 'minutes_off': 300},
        {'day': '2026-12-14', 'kind': 'OUT', 'ts': '2026-12-14T17:10:00', 'status': 'NORMAL_OUT', 'minutes_off': 0},
        {'day': '2026-12-13', 'kind': 'IN', 'ts': '2026-12-13T07:00:00', 'status': 'ON_TIME', 'minutes_off': 0},
      ];
      final v = todayView(recs, '2026-12-14');
      expect(v.big, '08:15');
      expect(v.detail, 'Ra lúc 17:10');
      expect(v.badge, 'Đi muộn 15 phút');
      expect(v.tone, 'warn');
    });
  });

  test('groupByDay + workHours', () {
    final g = groupByDay([
      {'day': '2026-12-14', 'kind': 'OUT', 'ts': '2026-12-14T17:05:00', 'status': 'NORMAL_OUT', 'minutes_off': 0},
      {'day': '2026-12-14', 'kind': 'IN', 'ts': '2026-12-14T08:20:00', 'status': 'LATE', 'minutes_off': 20},
      {'day': '2026-12-13', 'kind': 'IN', 'ts': '2026-12-13T07:50:00', 'status': 'ON_TIME', 'minutes_off': 0},
    ]);
    expect(g.length, 2);
    expect(g.first.day, '2026-12-14');
    expect(g.first.minutesLate, 20);
    expect(workHours(g.first.inTs, g.first.outTs), 8.8);
    expect(g[1].outTs, isNull);
    expect(workHours(null, 'x'), 0);
  });

  group('recognitionMessage', () {
    test('lỗi / không mặt / không nhận ra', () {
      expect(recognitionMessage(null, 1).tone, 'err');
      expect(recognitionMessage({'reason': 'no_face'}, 1).tone, 'warn');
      expect(recognitionMessage({'recognized': false, 'score': 0.2}, 1).text, contains('0.20'));
    });
    test('chống chấm hộ', () {
      final m = recognitionMessage({
        'recognized': true,
        'employee': {'id': 2, 'name': 'Bình'},
        'attendance': {'kind': 'IN', 'ts': '2026-12-14T08:00:00', 'status': 'ON_TIME'}
      }, 1);
      expect(m.tone, 'warn');
      expect(m.done, isFalse);
      expect(m.text, contains('không phải bạn'));
    });
    test('thành công và trùng', () {
      final ok = recognitionMessage({
        'recognized': true,
        'employee': {'id': 1, 'name': 'An'},
        'attendance': {'kind': 'IN', 'ts': '2026-12-14T07:59:00', 'status': 'ON_TIME'}
      }, 1);
      expect(ok.text, 'Vào 07:59 · Đúng giờ');
      expect(ok.done, isTrue);
      final dup = recognitionMessage({
        'recognized': true,
        'employee': {'id': 1, 'name': 'An'},
        'attendance': {'duplicate': true, 'ts': '2026-12-14T07:59:00'}
      }, 1);
      expect(dup.tone, 'info');
    });
  });
}
