// 样例 3：abs 的错误实现（论文 Listing 1.2 对应）
// 预期：验证失败，第二条 ensures 报错，这正是 APR 里被定位到的"可疑行"来源
method abs_bug(x: int) returns (res: int)
  ensures x >= 0 ==> res == x
  ensures x < 0 ==> res == -x
{
  if x >= 0 {
    return x;
  } else {
    return x * 1;   // <== 算术错误：应为 -x
  }
}
lemma check_0(x:int,res:int)
requires x >= 0
requires res == x
ensures x >= 0 ==> res == x
ensures x < 0 ==> res == -x
{

}

lemma check_1(x:int,res:int)
requires !(x >= 0)
requires res == x * 1
ensures x >= 0 ==> res == x
ensures x < 0 ==> res == -x
{

}

