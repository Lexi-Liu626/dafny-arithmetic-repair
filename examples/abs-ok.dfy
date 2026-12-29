// 样例 2：abs 的正确实现（用来对照样例 3）
// 预期：验证通过
method abs_ok(x: int) returns (res: int)
  ensures x >= 0 ==> res == x
  ensures x < 0 ==> res == -x
{
  if x >= 0 {
    return x;
  } else {
    return -x;
  }
}
