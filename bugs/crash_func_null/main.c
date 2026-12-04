#include <stdio.h>

void init(int *v)
{
    *v = 10;
}

int main(void)
{
    int x = 0;
    init(NULL);
    printf("%d\n", x);
    return 0;
}
