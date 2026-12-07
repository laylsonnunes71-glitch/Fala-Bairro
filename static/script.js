const $ = id => document.getElementById(id);
let usuario = null;
let editando = null;

async function api(caminho, metodo = 'GET', dados) {
    const resposta = await fetch('/api' + caminho, {
        method: metodo,
        headers: { 'Content-Type': 'application/json' },
        body: dados === undefined ? undefined : JSON.stringify(dados)
    });
    const resultado = await resposta.json();
    if (!resposta.ok) throw new Error(resultado.erro || 'Erro na operação.');
    return resultado;
}

function avisar(texto = '', erro = false) {
    $('aviso').textContent = texto;
    $('aviso').hidden = !texto;
    $('aviso').classList.toggle('erro', erro);
}

function mostrarCadastro(cadastro) {
    $('login-area').hidden = cadastro;
    $('cadastro-area').hidden = !cadastro;
    avisar();
}

async function entrar(conta) {
    usuario = conta;
    $('inicio').hidden = Boolean(conta);
    $('painel').hidden = !conta;
    $('sair').hidden = !conta;
    fecharEditor();
    if (conta) {
        $('papel').textContent = conta.admin ? 'PAINEL ADMINISTRATIVO' : 'ÁREA DO MORADOR';
        $('saudacao').textContent = 'Olá, ' + conta.nome + '!';
        $('subtitulo').textContent = conta.admin ? 'Atualize o status das denúncias.' : 'Registre e acompanhe o andamento das suas denúncias.';
        $('titulo-lista').textContent = conta.admin ? 'Denúncias recebidas' : 'Minhas denúncias';
        $('orientacao-lista').textContent = conta.admin ? 'Selecione o status de cada denúncia.' : 'Acompanhe aqui o status de cada denúncia.';
        $('filtro').value = 'Todas';
        $('nova').hidden = Boolean(conta.admin);
        await carregarDenuncias();
    } else {
        $('denuncias').replaceChildren();
        mostrarCadastro(false);
    }
}

function fecharEditor() {
    editando = null;
    $('form-denuncia').reset();
    $('editor').hidden = true;
}

function abrirEditor(denuncia) {
    editando = denuncia ? denuncia.id : null;
    $('form-denuncia').reset();
    $('titulo-editor').textContent = denuncia ? 'Editar denúncia' : 'Registrar denúncia';
    if (denuncia) {
        $('form-denuncia').elements.tipo.value = denuncia.tipo;
        $('form-denuncia').elements.descricao.value = denuncia.descricao;
        for (const campo of ['rua', 'numero', 'bairro', 'cidade', 'uf', 'referencia']) {
            $('form-denuncia').elements[campo].value = denuncia[campo] || '';
        }
    }
    $('form-denuncia').querySelector('button[type=submit]').textContent = denuncia ? 'Salvar alterações' : 'Enviar denúncia';
    $('editor').hidden = false;
    $('form-denuncia').elements.tipo.focus();
    $('editor').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function elemento(tag, texto, classe) {
    const item = document.createElement(tag);
    item.textContent = texto;
    if (classe) item.className = classe;
    return item;
}

async function carregarDenuncias() {
    const conta = usuario;
    if (!conta) return;
    const resultado = await api('/denuncias');
    if (usuario !== conta) return;
    const filtro = $('filtro').value;
    const denuncias = resultado.denuncias.filter(d => filtro === 'Todas' || d.status === filtro);
    const lista = $('denuncias');
    lista.replaceChildren();
    $('total').textContent = denuncias.length + ' registro(s)';
    if (!denuncias.length) {
        lista.append(elemento('p', 'Nenhuma denúncia encontrada.'));
        return;
    }
    for (const denuncia of denuncias) {
        const item = elemento('article', '', 'denuncia');
        const data = denuncia.criado_em.slice(0, 10).split('-').reverse().join('/');
        item.append(elemento('h3', denuncia.tipo + ' · #' + denuncia.id));
        item.append(elemento('p', denuncia.descricao));
        const endereco = [denuncia.rua, denuncia.numero, denuncia.bairro, [denuncia.cidade, denuncia.uf].filter(Boolean).join(' - ')].filter(Boolean).join(', ');
        item.append(elemento('p', 'Endereço: ' + (endereco || 'Não informado'), 'detalhes'));
        if (denuncia.referencia) item.append(elemento('p', 'Referência: ' + denuncia.referencia, 'detalhes'));
        item.append(elemento('p', (usuario.admin ? 'Morador: ' + denuncia.morador + ' (' + denuncia.email_morador + ') · ' : '') + data, 'detalhes'));
        const classes = {'Pendente': 'pendente', 'Aprovada': 'progresso', 'Em progresso': 'progresso', 'Concluída': 'aprovada', 'Rejeitada': 'rejeitada'};
        const acoes = elemento('div', '', 'acoes');
        if (usuario.admin) {
            const label = elemento('label', 'Status:');
            const seletor = elemento('select', '');
            for (const valor of ['Pendente', 'Aprovada', 'Em progresso', 'Concluída', 'Rejeitada']) {
                const opcao = elemento('option', valor);
                opcao.value = valor;
                seletor.append(opcao);
            }
            seletor.value = denuncia.status;
            label.append(seletor);
            const salvar = elemento('button', 'Salvar');
            salvar.onclick = async () => {
                salvar.disabled = true;
                try {
                    const resultado = await api('/denuncias/' + denuncia.id + '/status', 'PUT', {status: seletor.value});
                    await carregarDenuncias();
                    avisar(resultado.mensagem);
                } catch (erro) { avisar(erro.message, true); salvar.disabled = false; }
            };
            acoes.append(label, salvar);
            item.append(acoes);
            lista.append(item);
            continue;
        }
        item.append(elemento('span', 'Status: ' + denuncia.status, 'status ' + classes[denuncia.status]));
        if (denuncia.status !== 'Pendente') {
            lista.append(item);
            continue;
        }
        const editar = elemento('button', 'Editar', 'secundario');
        editar.onclick = () => abrirEditor(denuncia);
        const excluir = elemento('button', 'Excluir', 'excluir');
        excluir.onclick = async () => {
            if (!confirm('Deseja excluir esta denúncia?')) return;
            try {
                const resultado = await api('/denuncias/' + denuncia.id, 'DELETE');
                if (editando === denuncia.id) fecharEditor();
                await carregarDenuncias();
                avisar(resultado.mensagem);
            } catch (erro) { avisar(erro.message, true); }
        };
        acoes.append(editar, excluir);
        item.append(acoes);
        lista.append(item);
    }
}

function enviarFormulario(id, acao) {
    $(id).addEventListener('submit', async evento => {
        evento.preventDefault();
        const botao = evento.target.querySelector('button[type="submit"]');
        botao.disabled = true;
        try {
            await acao(Object.fromEntries(new FormData(evento.target)));
        } catch (erro) { avisar(erro.message, true); }
        finally { botao.disabled = false; }
    });
}

$('abrir-cadastro').onclick = () => mostrarCadastro(true);
$('abrir-login').onclick = () => mostrarCadastro(false);
$('nova').onclick = () => abrirEditor();
$('cancelar').onclick = fecharEditor;
$('atualizar').onclick = () => carregarDenuncias().catch(erro => avisar(erro.message, true));
$('filtro').onchange = $('atualizar').onclick;
$('sair').onclick = async () => {
    try { await api('/sair', 'POST', {}); await entrar(null); }
    catch (erro) { avisar(erro.message, true); }
};

enviarFormulario('cadastro', async dados => {
    const resultado = await api('/cadastro', 'POST', dados);
    $('cadastro').reset();
    mostrarCadastro(false);
    $('login').elements.email.value = dados.email;
    avisar(resultado.mensagem);
});

enviarFormulario('login', async dados => {
    const resultado = await api('/login', 'POST', dados);
    $('login').reset();
    avisar();
    await entrar(resultado.usuario);
});

enviarFormulario('form-denuncia', async dados => {
    const resultado = await api(editando ? '/denuncias/' + editando : '/denuncias', editando ? 'PUT' : 'POST', dados);
    fecharEditor();
    $('filtro').value = 'Todas';
    await carregarDenuncias();
    avisar(resultado.mensagem);
});

api('/sessao').then(resultado => entrar(resultado.usuario)).catch(erro => avisar(erro.message, true));
