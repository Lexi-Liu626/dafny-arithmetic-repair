// 样例 1：完全正确的程序（论文 Listing 1.1 对应）
// 预期：验证通过，0 errors
method example(n: int) returns (i: int)
  requires n >= 0
  ensures i == n
{
  i := 0;
  while i < n
    invariant 0 <= i <= n
  {
    i := i + 1;
  }
}
