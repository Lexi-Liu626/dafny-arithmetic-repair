// 样例 4：11 条返回路径，用于检验蕴含式编号解析（check_i）的可靠性
// 只有最后的 else 分支是错的（999 应为 100），正确答案是只标记最后那条 return
method many(x: int) returns (res: int)
  ensures res == 100
{
  if x == 0 { return 100; }
  else if x == 1 { return 100; }
  else if x == 2 { return 100; }
  else if x == 3 { return 100; }
  else if x == 4 { return 100; }
  else if x == 5 { return 100; }
  else if x == 6 { return 100; }
  else if x == 7 { return 100; }
  else if x == 8 { return 100; }
  else if x == 9 { return 100; }
  else { return 999; }   // <== 唯一错误行
}
