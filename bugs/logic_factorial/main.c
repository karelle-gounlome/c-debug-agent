#include <stdio.h>

int main(void)
{
    int f = 0;
    for (int i = 1; i <= 5; i++)
        f *= i;
    printf("%d\n", f);
    return 0;
}
