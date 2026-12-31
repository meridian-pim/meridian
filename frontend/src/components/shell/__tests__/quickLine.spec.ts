import { describe, it, expect } from 'vitest'
import { parseLine, typeCommand, type Kind } from '../quickLine'
import { suggestedEnd } from '../quickWrite'
const projects = [{ name: '物理', id: 5 }]
const parse = (line: string, kind: Kind = 'task') => parseLine(line, kind, '2026-12-31', projects)
describe('快速新建识别', () => {
  it.each(['；明天18：30', ';明天18:30', '；明天18。30', '；明天18．30'])(
    '仅时间位置识别 %s',
    (word) => {
      const result = parse(
        '完成物理作业 ' + word + ' ！下周五18。30 p1 ＃学习 ＋物理 ／a 15m ／r 每周一',
      )
      expect(result.title).toBe('完成物理作业')
      expect(result.fields).toEqual({
        start: '2027-01-01T18:30',
        due: '2027-01-08T18:30',
        priority: 1,
        tags: ['学习'],
        project: 5,
        reminder: '15',
        repeat: '每周一',
      })
    },
  )
  it('日程结束、待办截止与跨日默认时长', () => {
    expect(parse('会议 ；明天14：00-16：00', 'event').fields).toEqual({
      start: '2027-01-01T14:00',
      end: '2027-01-01T16:00',
    })
    expect(parse('作业 ；明天14：00-16：00').fields.due).toBe('2027-01-01T16:00')
    expect(suggestedEnd('2026-12-31T23:30')).toBe('2027-01-01T00:30')
  })
  it('自然语言只剥离识别前缀，支持撤销', () => {
    const line = '明天下午三点开会'
    expect(parse('明天下午三点一起开会')).toMatchObject({
      title: '一起开会',
      fields: { start: '2027-01-01T15:00' },
    })
    expect(parse(line)).toEqual({
      title: '开会',
      fields: { start: '2027-01-01T15:00' },
      natural: true,
    })
    expect(parseLine(line, 'task', '2026-12-31', [], true).title).toBe(line)
  })
  it.each([
    '合同；明天18：00！',
    'v1.2 3.14 18。30 ￥20.00 +86 13800000000',
    '今天18。30元',
    '今天三点建议',
    '明天下午三点五公斤',
    '明天三点注意事项',
    '联系 @联系 a@b.com /c p1 (task.1.12)',
    'abc+team@example.test #123',
    '；明天24：00 !上周八 ;2月30日',
    '同名 +未知 @张三',
    '@标题 /c p1 #工作 (task.1.12)',
  ])('保留 %s', (text) => {
    expect(parse(text)).toEqual({ title: text, fields: {}, natural: false })
    expect(typeCommand(text)).toBeUndefined()
  })
  it('同名不自动绑定，普通引号不禁用', () => {
    expect(parseLine('草稿 +物理', 'task', '2026-12-31', [...projects, ...projects]).title).toBe(
      '草稿 +物理',
    )
    expect(parse('“物理” p2').fields.priority).toBe(5)
    expect(parse('“物理” p2').title).toBe('“物理”')
  })
  it('普通 @ 文字不会吞掉后续独立命令', () => {
    const text = '@张三 /c @客户 (task.1.12)'
    expect(typeCommand(text)).toBe('contact')
    expect(parse(text).title.trim()).toMatch(/^@张三 +@客户 /)
  })
  it('类型命令按完整词识别', () => {
    expect(
      ['／日程', '/t', '/w', '/联系人', '/contact', 'https://example.test/e'].map(typeCommand),
    ).toEqual(['event', 'task', 'time', 'contact', undefined, undefined])
  })
})
