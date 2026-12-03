#include <stdio.h>

void to_upper(char *s)
{
    for (int i = 0; i < 3 ; i++)
        if (s[i] >= 'a' && s[i] <= 'z')
            s[i] = s[i] - 32;
}

int main(void)
{
    char word[] = "hello";
    to_upper(word);
    printf("%s\n", word);
    return 0;
}
