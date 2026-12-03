#include <stdio.h>

int sum(const int *t, int size)
{
    int total = 0;
    for (int i = 0; i < size; i++)
        total += t[i];
    return total;
}

int main(void)
{
    int t[5] = {1, 2, 3, 4, 5};
    printf("%d\n", sum(t, 4));
    return 0;
}
