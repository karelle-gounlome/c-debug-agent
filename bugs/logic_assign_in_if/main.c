#include <stdio.h>

int main(void)
{
    char s[] = "hello";
    int count = 0;
    for (int i = 0; s[i] != '\0'; i++)
        if (s[i] = 'l')
            count++;
    printf("%d\n", count);
    return 0;
}
