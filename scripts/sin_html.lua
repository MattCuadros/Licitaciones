-- El HTML escrito dentro de un informe se muestra como texto; solo <br> se respeta.
function RawInline(e)
  if e.text:match("^<[bB][rR]%s*/?>$") then return pandoc.LineBreak() end
  return pandoc.Str(e.text)
end
function RawBlock(e) return pandoc.Para({pandoc.Str(e.text)}) end
