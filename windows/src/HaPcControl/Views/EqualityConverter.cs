using System.Globalization;
using System.Windows.Data;

namespace HaPcControl.Views;

/// <summary>Returns whether two bound values are equal.</summary>
internal sealed class EqualityConverter : IMultiValueConverter
{
    public object Convert(object[] values, Type targetType, object? parameter, CultureInfo culture) =>
        values is [{ } left, { } right] && left.Equals(right);

    public object[] ConvertBack(
        object value,
        Type[] targetTypes,
        object? parameter,
        CultureInfo culture) => throw new NotSupportedException();
}
