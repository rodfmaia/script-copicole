from launcher.config import carregar_regras, salvar_regras
from launcher.regras import (
    MOVER,
    Regra,
    normalizar_tipos,
    origens_repetidas,
    tem_ciclo,
    validar_regra,
)


def test_regra_valida(pastas):
    origem, destino = map(str, pastas)
    assert validar_regra(Regra(origem, destino)) == []


def test_recusa_origem_igual_ao_destino(pastas):
    origem = str(pastas[0])
    assert validar_regra(Regra(origem, origem))
    # A mesma pasta escrita de outro jeito
    assert validar_regra(Regra(origem, origem.upper().replace("\\", "/") + "/"))


def test_recusa_destino_dentro_da_origem(pastas):
    origem = pastas[0]
    dentro = origem / "a" / "b"
    dentro.mkdir(parents=True)
    assert validar_regra(Regra(str(origem), str(dentro)))


def test_aceita_pastas_com_comeco_parecido(tmp_path):
    (tmp_path / "fotos").mkdir()
    (tmp_path / "fotos2").mkdir()
    assert validar_regra(Regra(str(tmp_path / "fotos"), str(tmp_path / "fotos2"))) == []


def test_recusa_pasta_vazia_relativa_ou_inexistente(pastas, tmp_path):
    destino = str(pastas[1])
    for origem in ("", "pasta", str(tmp_path / "nao_existe")):
        assert validar_regra(Regra(origem, destino))


def test_filtro_de_tipos():
    assert normalizar_tipos("pdf, .JPG; *.png pdf") == (".pdf", ".jpg", ".png")
    assert normalizar_tipos("  ") == ()
    assert Regra("a", "b", tipos=(".pdf",)).aceita("NOTA.PDF")
    assert not Regra("a", "b", tipos=(".pdf",)).aceita("foto.jpg")
    assert Regra("a", "b").aceita("sem_extensao")


def test_origens_repetidas():
    regras = [Regra("C:\\a", "C:\\b"), Regra("C:\\x", "C:\\b"), Regra("c:/A/", "C:\\c")]
    assert origens_repetidas(regras) == [[0, 2]]


def test_ciclo():
    ida = Regra("C:\\a", "C:\\b")
    meio = Regra("C:\\b", "C:\\c")
    volta = Regra("C:\\c", "C:\\a")
    assert not tem_ciclo([ida, meio])
    assert tem_ciclo([ida, meio, volta])
    so_pdf = Regra("C:\\a", "C:\\b", tipos=(".pdf",))
    so_jpg = Regra("C:\\b", "C:\\a", tipos=(".jpg",))
    assert not tem_ciclo([so_pdf, so_jpg])


def test_salvar_e_carregar(tmp_path):
    arquivo = tmp_path / "nova" / "regras.json"
    assert carregar_regras(arquivo) == ([], [])
    regras = [Regra("C:\\Ação", "D:\\b", MOVER, True, (".pdf",))]
    salvar_regras(regras, arquivo)
    assert carregar_regras(arquivo) == (regras, [])


def test_configuracao_estragada_e_guardada(tmp_path):
    arquivo = tmp_path / "regras.json"
    arquivo.write_text("{quebrado")
    regras, avisos = carregar_regras(arquivo)
    assert regras == [] and len(avisos) == 1
    assert (tmp_path / "regras.json.corrompido").read_text() == "{quebrado"


def test_regra_invalida_no_arquivo_e_desligada(tmp_path):
    arquivo = tmp_path / "regras.json"
    salvar_regras([Regra("C:\\a", "C:\\a", monitorar=True)], arquivo)
    regras, avisos = carregar_regras(arquivo)
    assert not regras[0].monitorar and len(avisos) == 1
